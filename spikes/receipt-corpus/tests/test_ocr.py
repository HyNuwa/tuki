import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from receipt_lab.workspace import encoded, initialize, publish_run, LabError, read_json
from tests.test_cli import snapshot


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lXcAAAAASUVORK5CYII=")


class OCRController(unittest.TestCase):
    @unittest.skipUnless(os.name=="nt","Windows Job Object integration")
    def test_early_launcher_exit_does_not_release_a_live_child(self):
        import psutil
        from receipt_lab.ocr import execute_worker, worker_environment
        with tempfile.TemporaryDirectory(prefix="receipt-lab-orphan-") as scratch:
            pid_file = Path(scratch)/"child.pid"
            child = "import os,time,pathlib;pathlib.Path("+repr(str(pid_file))+").write_text(str(os.getpid()));time.sleep(3)"
            parent = "import subprocess,sys;subprocess.Popen([sys.executable,'-B','-c',"+repr(child)+"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)"
            try:
                # Only this tiny lifetime fixture stubs the host-memory sensor.
                with patch("psutil.virtual_memory",return_value=SimpleNamespace(available=16*1024**3)):
                    result = execute_worker([sys.executable,"-B","-c",parent],worker_environment(),1)
                self.assertEqual(result["returncode"],124)
                self.assertTrue(pid_file.exists())
                self.assertFalse(psutil.pid_exists(int(pid_file.read_text())))
            finally:
                # The pre-fix fixture self-exits; never terminate unrelated processes.
                time.sleep(3.2)

    @unittest.skipUnless(os.name=="nt","Windows Job Object integration")
    def test_memory_sampling_includes_python_launcher_descendants(self):
        from receipt_lab.ocr import execute_worker, worker_environment
        code = "import subprocess,sys; subprocess.run([sys.executable,'-c','import time; data=bytearray(64*1024*1024); time.sleep(1.5)'])"
        with patch("psutil.virtual_memory",return_value=SimpleNamespace(available=16*1024**3)):
            result = execute_worker([sys.executable,"-B","-c",code],worker_environment(),10)
        self.assertEqual(result["returncode"],0)
        self.assertGreater(result["max_rss_bytes"],48*1024*1024)

    def test_resource_stop_preserves_attempt_without_fabricating_observation(self):
        from receipt_lab.ocr import run_ocr
        with tempfile.TemporaryDirectory(prefix="receipt-lab-resource-") as scratch:
            root = Path(scratch); workspace = root / "workspace"
            initialize(workspace)
            (root/"models").mkdir(); (root/"cache").mkdir()
            publish_run(workspace,"gen-fixture",{"plan.json":encoded({"samples":[{"sample_id":"a","family":"compact"}]}),"images/a.png":PNG})
            original = snapshot(workspace/"runs/gen-fixture")
            def runner(argv, environment, timeout):
                if "--input" in argv: raise LabError("ocr_memory_budget",5)
                return {"returncode":0,"stdout":encoded({"python":"3.12.0","packages":{"Pillow":"13.0.0","paddleocr":"3.7.0","paddlex":"3.7.2","paddlepaddle":"3.3.1"}})}
            with self.assertRaises(LabError) as error:
                run_ocr(workspace,"gen-fixture",sys.executable,root/"models",root/"cache",runner=runner)
            self.assertEqual(error.exception.exit_code,5)
            attempts = list((workspace/"runs").glob("attempt-*/report.json"))
            self.assertEqual(len(attempts),1)
            self.assertEqual(read_json(attempts[0])["error"],"ocr_memory_budget")
            self.assertFalse(list((workspace/"runs").glob("obs-*")))
            self.assertFalse((workspace/"runs/.ocr-lock").exists())
            self.assertEqual(original,snapshot(workspace/"runs/gen-fixture"))

    def test_completed_chunks_are_reused_without_repeating_inference(self):
        from receipt_lab.ocr import run_ocr
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            root, workspace = Path(scratch), Path(scratch) / "workspace"
            initialize(workspace)
            models, cache = root / "models", root / "cache"
            models.mkdir()
            cache.mkdir()
            plan = {"samples": [{"sample_id": "a", "family": "compact"}, {"sample_id": "b", "family": "weighted"}]}
            publish_run(workspace, "gen-fixture", {"plan.json": encoded(plan), "images/a.png": PNG, "images/b.png": PNG + b"fixture"})
            calls = []

            def runner(argv, environment, timeout):
                if "--input" in argv:
                    calls.append(Path(argv[argv.index("--input") + 1]).name)
                    value = {"schemaVersion": 1, "status": "ok", "models": {"detection": "PP-OCRv6_small_det", "recognition": "PP-OCRv6_small_rec"},
                             "image": {"width": 1, "height": 1, "coordinateSpace": "decoded_pixels_top_left"},
                             "regions": [{"text": "0", "score": 0.9, "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]]}]}
                else:
                    value = {"python": "3.12.0", "packages": {"Pillow": "13.0.0", "paddleocr": "3.7.0", "paddlex": "3.7.2", "paddlepaddle": "3.3.1"}}
                return {"returncode": 0, "stdout": encoded(value), "stderr": b"", "seconds": 0.01, "max_rss_bytes": 0}

            first = run_ocr(workspace, "gen-fixture", sys.executable, models, cache, limit=1, runner=runner)
            old = snapshot(workspace / "runs" / first["run_id"])
            second = run_ocr(workspace, "gen-fixture", sys.executable, models, cache, limit=2, runner=runner)
            self.assertEqual(calls, ["a.png", "b.png"])
            self.assertEqual(second["successful"], 2)
            self.assertEqual(second["reused"], 1)
            self.assertEqual(snapshot(workspace / "runs" / first["run_id"]), old)


if __name__ == "__main__":
    unittest.main()
