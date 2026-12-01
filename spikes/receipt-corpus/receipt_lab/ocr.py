"""Bounded raw PP-OCRv6 subprocesses and immutable, resumable observation chunks."""

import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time
import uuid

from receipt_lab.workspace import LabError, POLICY, checked_path, encoded, publish_run, read_json, read_run


REPO = Path(__file__).resolve().parents[3]
WORKER = REPO / "spikes/s3-extraction/ocr-worker"
PACKAGES = {"Pillow": "13.0.0", "paddleocr": "3.7.0", "paddlex": "3.7.2", "paddlepaddle": "3.3.1"}
MODEL_NAMES = {"detection": "PP-OCRv6_small_det", "recognition": "PP-OCRv6_small_rec"}


class WindowsJob:
    """Own descendants before their first instruction; no breakaway or inherited job handle."""

    def __init__(self):
        if os.name != "nt":
            raise LabError("ocr_job_control_unavailable",3)
        import ctypes as c
        from ctypes import wintypes as w

        self.c, self.handle = c, None
        self.api = c.WinDLL("kernel32",use_last_error=True)
        signatures = {
            "CreateJobObjectW":([c.c_void_p,w.LPCWSTR],w.HANDLE),
            "SetInformationJobObject":([w.HANDLE,c.c_int,c.c_void_p,w.DWORD],w.BOOL),
            "QueryInformationJobObject":([w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.c_void_p],w.BOOL),
            "AssignProcessToJobObject":([w.HANDLE,w.HANDLE],w.BOOL),
            "TerminateJobObject":([w.HANDLE,w.UINT],w.BOOL),
            "OpenProcess":([w.DWORD,w.BOOL,w.DWORD],w.HANDLE),
            "OpenThread":([w.DWORD,w.BOOL,w.DWORD],w.HANDLE),
            "ResumeThread":([w.HANDLE],w.DWORD),
            "CloseHandle":([w.HANDLE],w.BOOL)}
        for name,(arguments,result) in signatures.items():
            function = getattr(self.api,name)
            function.argtypes, function.restype = arguments,result

        class BasicLimits(c.Structure):
            _fields_ = [("process_time",c.c_longlong),("job_time",c.c_longlong),("flags",w.DWORD),
                        ("min_working",c.c_size_t),("max_working",c.c_size_t),("active",w.DWORD),
                        ("affinity",c.c_size_t),("priority",w.DWORD),("scheduling",w.DWORD)]

        class Limits(c.Structure):
            _fields_ = [("basic",BasicLimits),("io",c.c_ulonglong*6),("process_memory",c.c_size_t),
                        ("job_memory",c.c_size_t),("peak_process",c.c_size_t),("peak_job",c.c_size_t)]

        class ProcessIDs(c.Structure):
            _fields_ = [("assigned",w.DWORD),("listed",w.DWORD),("pids",c.c_size_t*1024)]

        self.ProcessIDs = ProcessIDs
        self.handle = self.api.CreateJobObjectW(None,None)
        limits = Limits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; never allow breakaway.
        if not self.handle or not self.api.SetInformationJobObject(self.handle,9,c.byref(limits),c.sizeof(limits)):
            self.close()
            raise LabError("ocr_job_control_unavailable",3)

    def start(self, process):
        import psutil
        handle = self.api.OpenProcess(0x101,False,process.pid)  # SET_QUOTA | TERMINATE
        try:
            if not handle or not self.api.AssignProcessToJobObject(self.handle,handle):
                raise LabError("ocr_job_control_unavailable",3)
        finally:
            if handle: self.api.CloseHandle(handle)
        threads = psutil.Process(process.pid).threads()
        if len(threads) != 1:
            raise LabError("ocr_job_control_unavailable",3)
        thread = self.api.OpenThread(2,False,threads[0].id)  # THREAD_SUSPEND_RESUME
        try:
            if not thread or self.api.ResumeThread(thread) != 1:
                raise LabError("ocr_job_control_unavailable",3)
        finally:
            if thread: self.api.CloseHandle(thread)

    def pids(self):
        value = self.ProcessIDs()
        if (not self.api.QueryInformationJobObject(self.handle,3,self.c.byref(value),self.c.sizeof(value),None)
                or value.assigned != value.listed or value.listed > 1024):
            raise LabError("ocr_job_control_unavailable",3)
        return list(value.pids[:value.listed])

    def kill(self):
        if not self.api.TerminateJobObject(self.handle,124):
            raise LabError("ocr_job_control_unavailable",3)

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def worker_environment():
    allowed = ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "COMSPEC", "PATHEXT")
    environment = {key: os.environ[key] for key in allowed if key in os.environ}
    environment.update(PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True", HF_HUB_OFFLINE="1",
                       TRANSFORMERS_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
                       PYTHONUTF8="1", PYTHONIOENCODING="utf-8", OMP_NUM_THREADS="2", MKL_NUM_THREADS="2")
    return environment


def execute_worker(argv, environment, timeout):
    import psutil

    if psutil.virtual_memory().available < 1024**3:
        raise LabError("ocr_memory_budget", 5)
    started, samples, limited, free_samples = time.monotonic(), [], [], []
    job = WindowsJob()
    process = None
    try:
        process = subprocess.Popen(argv, cwd=REPO, env=environment, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   creationflags=subprocess.CREATE_NO_WINDOW | 0x4)  # CREATE_SUSPENDED
        job.start(process)
    except BaseException:
        job.close()
        if process is not None:
            process.kill()
            process.communicate()
        raise
    stop = threading.Event()
    monitor_failed = []

    def monitor():
        while not stop.wait(0.5):
            try:
                rss = 0
                for pid in job.pids():
                    try:
                        rss += psutil.Process(pid).memory_info().rss
                    except psutil.NoSuchProcess:
                        pass
                samples.append(rss)
                available = psutil.virtual_memory().available
                free_samples.append(available)
                if rss > 8 * 1024**3 or available < 1024**3:
                    limited.append(True)
                    job.kill()
                    return
            except (psutil.Error, OSError, LabError):
                monitor_failed.append(True)
                try: job.kill()
                except LabError: pass
                return

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        try:
            stdout, stderr = process.communicate(timeout=max(0.001,timeout-(time.monotonic()-started)))
            while job.pids():
                if time.monotonic()-started >= timeout:
                    raise subprocess.TimeoutExpired(argv,timeout)
                time.sleep(0.05)
        except subprocess.TimeoutExpired:
            job.kill()
            stdout, stderr = process.communicate()
            deadline = time.monotonic()+2
            while job.pids():
                if time.monotonic() >= deadline:
                    raise LabError("ocr_job_control_unavailable",3)
                time.sleep(0.01)
            return {"returncode": 124, "stdout": encoded({"status": "error", "code": "upstream_timeout"}),
                    "stderr": b"", "seconds": time.monotonic() - started, "max_rss_bytes": max(samples, default=0)}
    finally:
        stop.set()
        watcher.join()
        job.close()
    if monitor_failed:
        raise LabError("ocr_job_control_unavailable",3)
    if limited:
        error = LabError("ocr_memory_budget", 5)
        error.observation = {"seconds":time.monotonic()-started,"max_sampled_child_rss_bytes":max(samples,default=0),
                             "min_sampled_host_available_bytes":min(free_samples,default=0)}
        raise error
    if len(stdout) + len(stderr) > 8 * 1024 * 1024:
        raise LabError("ocr_output_budget", 5)
    return {"returncode": process.returncode, "stdout": stdout, "stderr": stderr,
            "seconds": time.monotonic() - started, "max_rss_bytes": max(samples, default=0)}


def parse_worker(raw):
    from receipt_lab.sources import unique_object

    def reject(value):
        raise ValueError("nonfinite")

    try:
        value = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject)
        if not isinstance(value, dict) or value.get("status") != "ok":
            code = value.get("code") if isinstance(value, dict) else None
            allowed = {"runtime_unavailable", "model_missing", "model_integrity", "inference_failed", "input_limit",
                       "invalid_result", "invalid_input", "network_disabled", "upstream_timeout", "unsupported_image"}
            return {"status": "upstream_failed", "code": code if code in allowed else "upstream_failed"}
        if value.get("schemaVersion") != 1 or value.get("models") != MODEL_NAMES:
            raise ValueError("schema")
        image, regions = value["image"], value["regions"]
        w, h = image["width"], image["height"]
        if type(w) is not int or type(h) is not int or w <= 0 or h <= 0 or w * h > 20_000_000:
            raise ValueError("dimensions")
        if image["coordinateSpace"] != "decoded_pixels_top_left" or not isinstance(regions, list) or len(regions) > 1000:
            raise ValueError("regions")
        if sum(len(r.get("text", "")) for r in regions if isinstance(r, dict) and isinstance(r.get("text"), str)) > 100000:
            raise ValueError("characters")
        for region in regions:
            if type(region["text"]) is not str or len(region["text"]) > 4096:
                raise ValueError("text")
            if type(region["score"]) not in (int, float) or not math.isfinite(region["score"]) or not 0 <= region["score"] <= 1:
                raise ValueError("score")
            if len(region["polygon"]) != 4:
                raise ValueError("polygon")
            for point in region["polygon"]:
                if len(point) != 2 or any(type(x) not in (int, float) or not math.isfinite(x) for x in point) or not (0 <= point[0] <= w and 0 <= point[1] <= h):
                    raise ValueError("point")
        return value
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        raise LabError("invalid_ocr_result", 4) from None


def run_ocr(workspace, generation_run, python, models, cache, *, limit=None, timeout=180, budget=14400, progress=False, runner=None):
    runner = runner or execute_worker
    if not 1 <= timeout <= 180 or not 1 <= budget <= POLICY["run_max_seconds"]:
        raise LabError("invalid_ocr_budget", 2)
    started = time.monotonic()
    def remaining():
        seconds = budget - (time.monotonic() - started)
        if seconds <= 0:
            raise LabError("ocr_wall_budget",5)
        return seconds
    directory, generation = read_run(workspace, generation_run)
    plan = read_json(directory / "plan.json")["samples"]
    limit = len(plan) if limit is None else limit
    if type(limit) is not int or not 1 <= limit <= len(plan):
        raise LabError("invalid_ocr_limit", 2)
    python = checked_path(Path(python).absolute(), allow_git=True)
    models, cache = checked_path(Path(models).absolute()), checked_path(Path(cache).absolute())
    if not python.is_file() or not models.is_dir() or not cache.is_dir():
        raise LabError("ocr_runtime_unavailable", 3)
    environment = worker_environment()
    probe = ("import json,sys,hashlib,importlib.metadata as m; from pathlib import Path; "
             "sys.path.insert(0,sys.argv[1]); from assets import verify_models; verify_models(sys.argv[2]); "
             "print(json.dumps({'python':sys.version.split()[0],'packages':{d.metadata['Name']:d.version for d in m.distributions()},"
             "'models_sha256':hashlib.sha256((Path(sys.argv[1])/'models.json').read_bytes()).hexdigest()}))")
    measured = runner([str(python), "-B", "-c", probe, str(WORKER), str(models)], environment, min(timeout,30,remaining()))
    remaining()
    try:
        runtime = json.loads(measured["stdout"])
        packages = {name.lower(): version for name, version in runtime["packages"].items()}
        if (measured["returncode"] or runtime["models_sha256"] != hashlib.sha256((WORKER/"models.json").read_bytes()).hexdigest()
                or not runtime["python"].startswith("3.12.") or any(packages.get(k.lower()) != v for k, v in PACKAGES.items())):
            raise ValueError("runtime")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise LabError("ocr_runtime_unavailable", 3) from None
    pin = {"runtime": runtime, "python_sha256": hashlib.sha256(python.read_bytes()).hexdigest(),
           "worker_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(WORKER.iterdir()) if p.suffix == ".py" or p.name in ("models.json", "requirements.lock")},
           "timeout": timeout, "rss_limit_bytes": 8 * 1024**3, "host_available_floor_bytes": 1024**3,
           "memory_sampling_scope":"windows_job_rss_v2", "job_control":"windows_suspended_kill_on_close_v1",
           "controller_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    key = hashlib.sha256(encoded(pin)).hexdigest()[:16]
    summary_id = f"ocr-{generation_run[4:]}-{key}-n{limit}"
    if (Path(workspace) / "runs" / summary_id).exists():
        raise LabError("destination_exists", 3)
    selected, seen = [], set()
    for sample in plan:
        if sample["family"] not in seen:
            selected.append(sample)
            seen.add(sample["family"])
    selected += [sample for sample in plan if sample not in selected]
    selected = selected[:limit]
    lock = Path(workspace) / "runs/.ocr-lock"
    token = uuid.uuid4().hex.encode()
    try:
        with lock.open("xb") as output:
            output.write(token)
    except FileExistsError:
        raise LabError("ocr_job_locked", 3) from None
    observations, executed, reused, durations = [], 0, 0, []
    try:
        for sample in selected:
            if time.monotonic() - started >= budget:
                raise LabError("ocr_wall_budget", 5)
            image = directory / f"images/{sample['sample_id']}.png"
            image_sha = hashlib.sha256(image.read_bytes()).hexdigest()
            observation_id = "obs-" + hashlib.sha256((key + image_sha).encode()).hexdigest()[:32] + "-ok"
            observation_path = Path(workspace) / "runs" / observation_id
            if observation_path.exists():
                _, prior = read_run(workspace, observation_id)
                outcome = prior["metadata"]
                if outcome["status"] != "ok":
                    raise LabError("invalid_cached_observation",4)
                reused += 1
            else:
                effective_timeout = min(timeout,remaining())
                try:
                    result = runner([str(python), "-B", str(WORKER / "worker.py"), "--input", str(image),
                                     "--models-dir", str(models), "--cache-dir", str(cache)], environment,
                                    effective_timeout)
                except LabError as error:
                    if error.exit_code == 5:
                        report = {"status":"resource_blocked","error":error.code,"completed":len(observations),
                                  "requested":limit,"failed_sample_id":sample["sample_id"],
                                  "observation":getattr(error,"observation",None),"empty_positive_created":False}
                        publish_run(workspace,"attempt-"+uuid.uuid4().hex,{"report.json":encoded(report),"pin.json":encoded(pin)},
                                    {"stage":"ocr_attempt","generation_run":generation_run})
                    raise
                try:
                    parsed = parse_worker(result["stdout"])
                    status = "ok" if result["returncode"] == 0 and parsed["status"] == "ok" else "upstream_failed"
                except LabError:
                    status, parsed = "invalid_result", {}
                if hashlib.sha256(image.read_bytes()).hexdigest() != image_sha:
                    raise LabError("ocr_source_changed", 4)
                outcome = {"status": status, "input_sha256": image_sha, "pin_sha256": hashlib.sha256(encoded(pin)).hexdigest(),
                           "seconds": result["seconds"], "max_sampled_rss_bytes": result["max_rss_bytes"], "returncode": result["returncode"],
                           "error_code": parsed.get("code"), "effective_timeout_seconds":effective_timeout}
                if status != "ok":
                    observation_id = "attempt-" + uuid.uuid4().hex
                publish_run(workspace, observation_id, {"response.json": result["stdout"], "stderr.txt": result["stderr"]}, outcome)
                durations.append(result["seconds"])
                executed += 1
                if parsed.get("code") in {"runtime_unavailable", "model_missing", "model_integrity", "network_disabled"}:
                    raise LabError("ocr_prerequisite_blocked", 3)
                if parsed.get("code") == "upstream_timeout" and effective_timeout < timeout:
                    raise LabError("ocr_wall_budget",5)
            if outcome["input_sha256"] != image_sha or outcome["pin_sha256"] != hashlib.sha256(encoded(pin)).hexdigest():
                raise LabError("ocr_lineage_changed", 4)
            observations.append({"sample_id": sample["sample_id"], "observation_run": observation_id, **outcome})
            if progress:
                print(json.dumps({"status": "ocr_progress", "completed": len(observations), "requested": limit, "executed": executed, "reused": reused}), file=sys.stderr, flush=True)
            if len(durations) == 8 and statistics.median(durations) * (limit - len(observations)) * 1.5 > budget - (time.monotonic() - started):
                raise LabError("ocr_forecast_over_budget", 5)
        successful = sum(row["status"] == "ok" for row in observations)
        remaining()
        if successful != limit:
            summary_id = "attempt-" + uuid.uuid4().hex
        report = {"status": "ocr_complete" if successful == limit else "processed_with_failures", "run_id": summary_id,
                  "requested": limit, "successful": successful, "failed": limit - successful,
                  "executed": executed, "reused": reused, "elapsed_seconds": round(time.monotonic() - started, 3),
                  "median_executed_seconds": statistics.median(durations) if durations else None,
                  "max_sampled_child_rss_bytes": max((row["max_sampled_rss_bytes"] for row in observations), default=0)}
        publish_run(workspace, summary_id, {"observations.json": encoded(observations), "pin.json": encoded(pin), "report.json": encoded(report)},
                    {"generation_run": generation_run, "stage": "ocr"})
        return report
    finally:
        if lock.exists() and lock.read_bytes() == token:
            lock.unlink()
