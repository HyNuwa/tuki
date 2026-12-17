"""Offline SHA-256-pinned RapidOCR >= 3.10 ONNX Runtime CPU engine for production worker.

Zero runtime dependency on spikes/. Enforces exact ONNX model hashes before loading, blocks
Python network sockets during init and inference, applies bounded 90/180/270 deg orientation
recovery, and computes exact inverse homographies back to the prepared image frame.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import socket
import statistics
import sys
import time


ONNX_MODEL_MANIFEST = {
    "detection": {
        "name": "PP-OCRv6_det_small",
        "filename": "PP-OCRv6_det_small.onnx",
        "bytes": 9_929_594,
        "sha256": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    },
    "recognition": {
        "name": "PP-OCRv6_rec_small",
        "filename": "PP-OCRv6_rec_small.onnx",
        "bytes": 21_234_383,
        "sha256": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
    },
}


class WorkerError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class OCRDocument:
    width: int
    height: int
    regions: tuple[dict, ...]
    ocr_runtime: str
    ocr_models: str
    elapsed_ms: float
    rotation_applied_deg: int
    rotation_to_prepared: tuple[float, ...]
    working_rss_bytes: int | None
    peak_rss_bytes: int | None


@contextmanager
def python_network_offline():
    """Deny Python socket calls so RapidOCR cannot download models silently at runtime."""

    def deny(*_args, **_kwargs):
        raise WorkerError("network_disabled")

    targets = (
        (socket, "create_connection"),
        (socket, "getaddrinfo"),
        (socket.socket, "connect"),
        (socket.socket, "connect_ex"),
        (socket.socket, "sendto"),
    )
    originals = [(owner, name, getattr(owner, name)) for owner, name in targets]
    try:
        for owner, name, _ in originals:
            setattr(owner, name, deny)
        yield
    finally:
        for owner, name, method in originals:
            setattr(owner, name, method)


def current_rss_bytes() -> int | None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (key, ctypes.c_size_t)
                for key in ("peak", "working", "pagedPeak", "paged", "nonpagedPeak", "nonpaged", "pagefile", "pagefilePeak")
            ]

        value = Counters()
        value.cb = ctypes.sizeof(value)
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        measure = ctypes.windll.psapi.GetProcessMemoryInfo
        measure.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        measure.restype = wintypes.BOOL
        if not measure(current(), ctypes.byref(value), value.cb):
            return None
        return int(value.working)
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) * 1024
        except OSError:
            pass
    import resource

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == "darwin" else value * 1024)


def peak_rss_bytes() -> int | None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (key, ctypes.c_size_t)
                for key in ("peak", "working", "pagedPeak", "paged", "nonpagedPeak", "nonpaged", "pagefile", "pagefilePeak")
            ]

        value = Counters()
        value.cb = ctypes.sizeof(value)
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        measure = ctypes.windll.psapi.GetProcessMemoryInfo
        measure.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        measure.restype = wintypes.BOOL
        if not measure(current(), ctypes.byref(value), value.cb):
            return None
        return int(value.peak)
    import resource

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == "darwin" else value * 1024)


def rotation_to_prepared(deg_cw: int, src_width: int, src_height: int) -> list[float]:
    """Row-major 3x3 inverse homography mapping rotated OCR coords back to src_width x src_height.

    Forward rotations use np.rot90(img, k):
    - deg_cw = 0   (k=0): identity
    - deg_cw = 90  (k=3): x_rot = H - 1 - y_src, y_rot = x_src       -> inv: x_src = y_rot, y_src = H - 1 - x_rot
    - deg_cw = 180 (k=2): x_rot = W - 1 - x_src, y_rot = H - 1 - y   -> inv: x_src = W - 1 - x_rot, y_src = H - 1 - y_rot
    - deg_cw = 270 (k=1): x_rot = y_src, y_rot = W - 1 - x_src       -> inv: x_src = W - 1 - y_rot, y_src = x_rot
    """
    w = float(src_width)
    h = float(src_height)
    if deg_cw == 90:
        return [0.0, 1.0, 0.0, -1.0, 0.0, h - 1.0, 0.0, 0.0, 1.0]
    if deg_cw == 180:
        return [-1.0, 0.0, w - 1.0, 0.0, -1.0, h - 1.0, 0.0, 0.0, 1.0]
    if deg_cw == 270:
        return [0.0, -1.0, w - 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    return [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_onnx_models(models_dir, *, manifest=None):
    """Verify exact local ONNX model existence, byte size, and SHA-256 before loading."""
    spec = manifest or ONNX_MODEL_MANIFEST
    root = Path(models_dir)
    if not root.is_dir() or root.is_symlink():
        raise WorkerError("model_missing")
    resolved = {}
    for role, entry in spec.items():
        candidate = root / entry["filename"]
        if not candidate.is_file() or candidate.is_symlink():
            raise WorkerError("model_missing")
        if candidate.stat().st_size != entry["bytes"] or _file_sha256(candidate) != entry["sha256"]:
            raise WorkerError("model_integrity_failed")
        resolved[role] = candidate
    return resolved


def _rapidocr_regions_from(output):
    boxes = getattr(output, "boxes", None)
    txts = getattr(output, "txts", None)
    scores = getattr(output, "scores", None)
    if boxes is None or txts is None or scores is None:
        return []
    regions = []
    for box, text, score in zip(boxes, txts, scores):
        text_str = str(text or "").strip()
        if not text_str:
            continue
        pts = [[round(float(pt[0]), 2), round(float(pt[1]), 2)] for pt in box]
        if len(pts) != 4:
            continue
        regions.append({"text": text_str, "score": round(float(score), 4), "polygon": pts})
    return regions


def _normalize_regions(raw, width: int, height: int):
    normalized = []
    for idx, reg in enumerate(_rapidocr_regions_from(raw)):
        score = reg["score"]
        if not math.isfinite(score):
            continue
        pts = []
        for x, y in reg["polygon"]:
            if not (math.isfinite(x) and math.isfinite(y)):
                pts = []
                break
            pts.append([max(0.0, min(float(width), float(x))), max(0.0, min(float(height), float(y)))])
        if len(pts) != 4:
            continue
        normalized.append(
            {
                "line_id": f"L{idx + 1}",
                "text": reg["text"],
                "score": max(0.0, min(1.0, float(score))),
                "polygon": pts,
            }
        )
    return normalized


def _orientation_metrics(regions):
    if not regions:
        return 0, 0.0, 0.0
    ratios = []
    scores = []
    for reg in regions:
        xs = [pt[0] for pt in reg["polygon"]]
        ys = [pt[1] for pt in reg["polygon"]]
        bw = max(1.0, max(xs) - min(xs))
        bh = max(1.0, max(ys) - min(ys))
        ratios.append(bw / bh)
        scores.append(reg["score"])
    return len(regions), statistics.median(ratios), statistics.mean(scores)


def _build_offline_rapidocr(verified_models, *, intra_threads=2, max_side_len=4000, enable_cpu_mem_arena=False, lang_type="es"):
    from rapidocr import EngineType, ModelType, OCRVersion, RapidOCR

    params = {
        "Global.use_cls": False,
        "Global.max_side_len": int(max_side_len),
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": int(intra_threads),
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.onnxruntime.enable_cpu_mem_arena": bool(enable_cpu_mem_arena),
        "Det.engine_type": EngineType.ONNXRUNTIME,
        "Det.ocr_version": OCRVersion.PPOCRV6,
        "Det.model_type": ModelType.SMALL,
        "Det.model_path": str(verified_models["detection"]),
        "Rec.engine_type": EngineType.ONNXRUNTIME,
        "Rec.ocr_version": OCRVersion.PPOCRV6,
        "Rec.model_type": ModelType.SMALL,
        "Rec.lang_type": lang_type,
        "Rec.model_path": str(verified_models["recognition"]),
    }
    with python_network_offline():
        return RapidOCR(params=params)


class RapidOCREngine:
    """Resident offline-pinned RapidOCR ONNX CPU engine with bounded auto-rotation."""

    def __init__(
        self,
        models_dir=None,
        *,
        intra_threads=2,
        max_side_len=4000,
        enable_cpu_mem_arena=False,
        auto_rotate=True,
        manifest=None,
        engine_factory=None,
    ):
        self.auto_rotate = bool(auto_rotate)
        spec = manifest or ONNX_MODEL_MANIFEST
        if engine_factory is not None:
            self._engine = engine_factory()
            self.ocr_runtime = "rapidocr-injected"
            self.ocr_models = "injected"
        else:
            verified = verify_onnx_models(models_dir, manifest=spec)
            self._engine = _build_offline_rapidocr(
                verified,
                intra_threads=intra_threads,
                max_side_len=max_side_len,
                enable_cpu_mem_arena=enable_cpu_mem_arena,
            )
            import onnxruntime
            from importlib.metadata import version

            self.ocr_runtime = f"rapidocr=={version('rapidocr')};onnxruntime=={onnxruntime.__version__}"
            self.ocr_models = (
                f"{spec['detection']['name']}@{spec['detection']['sha256'][:12]};"
                f"{spec['recognition']['name']}@{spec['recognition']['sha256'][:12]}"
            )

    def extract_bgr(self, bgr, width: int, height: int) -> OCRDocument:
        """Run offline OCR on a BGR numpy array with bounded 90/180/270 orientation recovery."""
        t0 = time.perf_counter()
        with python_network_offline():
            best_regs = _normalize_regions(self._engine(bgr), width, height)
            best_w, best_h = width, height
            best_deg = 0
            n0, med_wh0, mean_sc0 = _orientation_metrics(best_regs)

            if self.auto_rotate and n0 >= 4 and getattr(bgr, "ndim", 0) >= 2:
                import numpy as np

                if med_wh0 < 0.70:
                    candidates = []
                    for deg, k in ((90, 3), (270, 1)):
                        rot = np.ascontiguousarray(np.rot90(bgr, k=k))
                        rot_w, rot_h = height, width
                        rot_regs = _normalize_regions(self._engine(rot), rot_w, rot_h)
                        rn, r_wh, r_sc = _orientation_metrics(rot_regs)
                        if rn >= 4 and r_wh >= 1.0:
                            candidates.append((r_sc, r_wh, deg, rot_w, rot_h, rot_regs))
                    if candidates:
                        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
                        top_sc, _top_wh, top_deg, top_w, top_h, top_regs = candidates[0]
                        if top_sc >= 0.80 or top_sc >= mean_sc0 - 0.05:
                            best_deg, best_w, best_h, best_regs = top_deg, top_w, top_h, top_regs
                elif mean_sc0 < 0.78:
                    rot = np.ascontiguousarray(np.rot90(bgr, k=2))
                    rot_regs = _normalize_regions(self._engine(rot), width, height)
                    rn, r_wh, r_sc = _orientation_metrics(rot_regs)
                    if rn >= 4 and r_wh >= 1.0 and r_sc >= mean_sc0 + 0.10:
                        best_deg, best_w, best_h, best_regs = 180, width, height, rot_regs

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return OCRDocument(
            width=best_w,
            height=best_h,
            regions=tuple(best_regs),
            ocr_runtime=self.ocr_runtime,
            ocr_models=self.ocr_models,
            elapsed_ms=round(elapsed_ms, 3),
            rotation_applied_deg=best_deg,
            rotation_to_prepared=tuple(rotation_to_prepared(best_deg, width, height)),
            working_rss_bytes=current_rss_bytes(),
            peak_rss_bytes=peak_rss_bytes(),
        )
