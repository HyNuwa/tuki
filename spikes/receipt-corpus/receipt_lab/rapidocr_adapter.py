"""Offline-pinned RapidOCR >= 3.10 ONNX Runtime CPU adapter for Tuki receipt parsing.

Enforces SHA-256 model integrity before session creation, blocks Python network sockets
during initialization and inference, applies EXIF orientation and pixel caps, and emits
immutable OCRDocument records compatible with receipt_lab.spatial_parser.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import io
import math
from pathlib import Path
import socket
import statistics
import time
import warnings

from receipt_lab.spatial_eval import current_rss_bytes, peak_rss_bytes, rapidocr_regions_from
from receipt_lab.spatial_parser import parse_spatial_receipt
from receipt_lab.workspace import LabError, atomic_new, checked_path


MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 4_000_000
ALLOWED_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "AVIF"})
ALLOWED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".avif"})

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


@dataclass(frozen=True)
class OCRDocument:
    width: int
    height: int
    regions: tuple[dict, ...]
    engine_version: str
    model_version: str
    elapsed_s: float
    working_rss_bytes: int | None
    peak_rss_bytes: int | None
    rotation_applied_deg: int = 0


@contextmanager
def python_network_offline():
    """Deny Python socket calls so RapidOCR cannot download models silently at runtime."""

    def deny(*_args, **_kwargs):
        raise LabError("network_disabled", 3)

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
    """Verify exact local ONNX model existence, size, and SHA-256 before loading."""
    spec = manifest or ONNX_MODEL_MANIFEST
    root = Path(models_dir)
    if not root.is_dir() or root.is_symlink():
        raise LabError("model_missing", 3)

    resolved = {}
    for role, entry in spec.items():
        candidate = root / entry["filename"]
        if not candidate.is_file() or candidate.is_symlink():
            raise LabError("model_missing", 3)
        if candidate.stat().st_size != entry["bytes"] or _file_sha256(candidate) != entry["sha256"]:
            raise LabError("model_integrity_failed", 4)
        resolved[role] = candidate
    return resolved


def stage_verified_onnx_models(source_dir, dest_dir, *, manifest=None):
    """Verify source ONNX models and publish immutable copies into an outside-Git directory."""
    spec = manifest or ONNX_MODEL_MANIFEST
    verified_src = verify_onnx_models(source_dir, manifest=spec)
    target = checked_path(dest_dir)
    target.mkdir(parents=True, exist_ok=True)
    for role, src_path in verified_src.items():
        dst_path = target / spec[role]["filename"]
        if not dst_path.exists():
            atomic_new(dst_path, src_path.read_bytes())
    return verify_onnx_models(target, manifest=spec)


def decode_safe_bgr(image_path, *, max_bytes=MAX_IMAGE_BYTES, max_pixels=MAX_IMAGE_PIXELS):
    """Safely decode, EXIF-transpose, strip metadata, pixel-cap, and convert to BGR array."""
    import numpy as np
    from PIL import Image, ImageOps

    try:
        path = Path(image_path)
        if path.suffix.lower() not in ALLOWED_EXTENSIONS or not path.is_file() or path.is_symlink():
            raise LabError("invalid_input", 2)
        if path.stat().st_size > max_bytes:
            raise LabError("input_limit", 5)
        with path.open("rb") as handle:
            data = handle.read(max_bytes + 1)
        if not data or len(data) > max_bytes:
            raise LabError("input_limit", 5)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as img:
                if img.format not in ALLOWED_FORMATS or getattr(img, "n_frames", 1) != 1:
                    raise LabError("unsupported_image", 2)
                img.load()
                oriented = ImageOps.exif_transpose(img).convert("RGB")
                # Fresh raster strips EXIF/GPS metadata completely before inference.
                rgb = Image.frombytes("RGB", oriented.size, oriented.tobytes())
        if rgb.width * rgb.height > max_pixels:
            scale = (max_pixels / (rgb.width * rgb.height)) ** 0.5
            new_w = max(2, int(rgb.width * scale))
            new_h = max(2, int(rgb.height * scale))
            rgb = rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)
        width, height = rgb.size
        bgr = np.asarray(rgb)[:, :, ::-1].copy()
        return bgr, width, height
    except LabError:
        raise
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise LabError("input_limit", 5) from None
    except Exception:
        raise LabError("invalid_input", 2) from None


def _build_offline_rapidocr(
    verified_models,
    *,
    intra_threads=2,
    max_side_len=4000,
    enable_cpu_mem_arena=False,
    lang_type="es",
):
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


def _normalize_regions(raw, width, height):
    normalized = []
    for idx, reg in enumerate(rapidocr_regions_from(raw)):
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
                "region_id": f"r{idx}",
                "text": reg["text"],
                "score": max(0.0, min(1.0, float(score))),
                "polygon": pts,
            }
        )
    return normalized


def _orientation_metrics(regions):
    """Return (region_count, median_box_width_height_ratio, mean_recognition_score)."""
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


class RapidOCREngine:
    """Persistent resident offline-pinned RapidOCR ONNX CPU worker."""

    def __init__(
        self,
        models_dir,
        *,
        intra_threads=2,
        max_pixels=MAX_IMAGE_PIXELS,
        max_side_len=4000,
        enable_cpu_mem_arena=False,
        auto_rotate=True,
        manifest=None,
        engine_factory=None,
        decoder=None,
    ):
        self.max_pixels = int(max_pixels)
        self.auto_rotate = bool(auto_rotate)
        self._decoder = decoder or (lambda path, max_pixels: decode_safe_bgr(path, max_pixels=max_pixels))
        spec = manifest or ONNX_MODEL_MANIFEST
        if engine_factory is not None:
            self._engine = engine_factory()
            self.engine_version = "rapidocr-injected"
            self.model_version = "injected"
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

            self.engine_version = f"rapidocr=={version('rapidocr')};onnxruntime=={onnxruntime.__version__}"
            self.model_version = (
                f"{spec['detection']['name']}@{spec['detection']['sha256'][:12]};"
                f"{spec['recognition']['name']}@{spec['recognition']['sha256'][:12]}"
            )

    def extract(self, image_path) -> OCRDocument:
        """Run offline OCR on one image with bounded 90/180/270 orientation recovery."""
        bgr, width, height = self._decoder(image_path, self.max_pixels)
        t0 = time.perf_counter()
        with python_network_offline():
            raw = self._engine(bgr)
            best_regs = _normalize_regions(raw, width, height)
            best_w, best_h = width, height
            best_deg = 0
            n0, med_wh0, mean_sc0 = _orientation_metrics(best_regs)

            if self.auto_rotate and n0 >= 4 and getattr(bgr, "ndim", 0) >= 2:
                import numpy as np

                if med_wh0 < 0.70:
                    # Predominantly vertical boxes -> try 90 CW (k=3) and 270 CW (k=1).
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
                    # Horizontal boxes with low recognition confidence -> single 180 deg retry.
                    rot = np.ascontiguousarray(np.rot90(bgr, k=2))
                    rot_regs = _normalize_regions(self._engine(rot), width, height)
                    rn, r_wh, r_sc = _orientation_metrics(rot_regs)
                    if rn >= 4 and r_wh >= 1.0 and r_sc >= mean_sc0 + 0.10:
                        best_deg, best_w, best_h, best_regs = 180, width, height, rot_regs

        elapsed_s = time.perf_counter() - t0

        return OCRDocument(
            width=best_w,
            height=best_h,
            regions=tuple(best_regs),
            engine_version=self.engine_version,
            model_version=self.model_version,
            elapsed_s=round(elapsed_s, 4),
            working_rss_bytes=current_rss_bytes(),
            peak_rss_bytes=peak_rss_bytes(),
            rotation_applied_deg=best_deg,
        )

    def extract_and_parse(
        self,
        image_path,
        *,
        currency="ARS",
        scale=2,
        qr_total_atomic=None,
        ocr_min_score=0.60,
    ) -> dict:
        """Run offline RapidOCR ONNX + Tier 0 spatial parser end-to-end."""
        doc = self.extract(image_path)
        t0 = time.perf_counter()
        prediction = parse_spatial_receipt(
            list(doc.regions),
            currency=currency,
            scale=scale,
            qr_total_atomic=qr_total_atomic,
            ocr_min_score=ocr_min_score,
        )
        parser_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "ocr": {
                "width": doc.width,
                "height": doc.height,
                "regionCount": len(doc.regions),
                "rotationAppliedDeg": doc.rotation_applied_deg,
                "engineVersion": doc.engine_version,
                "modelVersion": doc.model_version,
                "elapsedSeconds": doc.elapsed_s,
                "workingRssBytes": doc.working_rss_bytes,
                "peakRssBytes": doc.peak_rss_bytes,
            },
            "parserMs": round(parser_ms, 4),
            "prediction": prediction,
        }
