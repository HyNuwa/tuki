"""Persistent offline JSON-lines production worker (E1-E5: OpenCV + RapidOCR ONNX + Tier 0).

Protocol (one JSON line per request on stdin, one JSON line response on stdout):
- {"mode": "prepare", "image": "<base64>"}
- {"mode": "extract_and_parse", "image": "<base64>", "country": "AR"}
- {"mode": "extract", "image": "<base64>"}  (backward-compatible E4-only mode)

No receipt scratch files are written to disk; Python network sockets are blocked during OCR.
"""

import base64
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import json
import os
import sys
import time
import warnings

from tuki_ocr.rapidocr_engine import (
    RapidOCREngine,
    WorkerError,
    current_rss_bytes,
    peak_rss_bytes,
)
from tuki_ocr.ticket_projector import project_receipt_and_lines


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_INTERNAL_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 4_000_000
ALLOWED_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "AVIF"})
COUNTRY_CURRENCY = {
    "AR": ("ARS", 2),
}


class ContentFailure(Exception):
    pass


@contextmanager
def quiet_runtime():
    """Silence both Python and native C/C++ stdout/stderr so JSON-lines framing stays clean."""
    with open(os.devnull, "w", encoding="utf-8") as sink:
        saved = [os.dup(fd) for fd in (1, 2)]
        try:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
            with redirect_stdout(sink), redirect_stderr(sink):
                yield
        finally:
            for fd, original in zip((1, 2), saved):
                os.dup2(original, fd)
                os.close(original)


def decode_image(data: bytes, *, upload: bool = False):
    from PIL import Image

    try:
        limit = MAX_UPLOAD_BYTES if upload else MAX_INTERNAL_BYTES
        if not data or len(data) > limit:
            raise ContentFailure("archivo_invalido")
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            if image.format not in ALLOWED_FORMATS or getattr(image, "n_frames", 1) != 1:
                raise ContentFailure("archivo_invalido")
            image.load()
        return image
    except ContentFailure:
        raise
    except Exception:
        raise ContentFailure("archivo_invalido") from None


def orientation_matrix(orientation: int, width: int, height: int) -> list[float]:
    """Inverse EXIF transform mapping EXIF-oriented coords back to original raster."""
    return {
        2: [-1.0, 0.0, float(width - 1), 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
        3: [-1.0, 0.0, float(width - 1), 0.0, -1.0, float(height - 1), 0.0, 0.0, 1.0],
        4: [1.0, 0.0, 0.0, 0.0, -1.0, float(height - 1), 0.0, 0.0, 1.0],
        5: [0.0, 1.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0],
        6: [0.0, 1.0, 0.0, -1.0, 0.0, float(height - 1), 0.0, 0.0, 1.0],
        7: [0.0, -1.0, float(width - 1), -1.0, 0.0, float(height - 1), 0.0, 0.0, 1.0],
        8: [0.0, -1.0, float(width - 1), 1.0, 0.0, 0.0, 0.0, 0.0, 1.0],
    }.get(orientation, [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0])


class WorkerPipeline:
    """Resident offline E1-E5 worker pipeline."""

    def __init__(
        self,
        *,
        models_dir=None,
        min_side: int = 600,
        min_sharpness: float = 100.0,
        intra_threads: int = 2,
        auto_rotate: bool = True,
        engine_factory=None,
    ):
        self.models_dir = models_dir
        self.min_side = int(min_side)
        self.min_sharpness = float(min_sharpness)
        self.intra_threads = int(intra_threads)
        self.auto_rotate = bool(auto_rotate)
        self._engine_factory = engine_factory
        self._ocr: RapidOCREngine | None = None

    def _get_ocr(self) -> RapidOCREngine:
        if self._ocr is None:
            if self._engine_factory is not None:
                self._ocr = RapidOCREngine(auto_rotate=self.auto_rotate, engine_factory=self._engine_factory)
            else:
                mdir = self.models_dir or os.environ.get("OCR_MODELS_DIR")
                if not mdir:
                    raise WorkerError("model_missing")
                self._ocr = RapidOCREngine(
                    mdir,
                    intra_threads=self.intra_threads,
                    enable_cpu_mem_arena=False,
                    auto_rotate=self.auto_rotate,
                )
        return self._ocr

    def prepare(self, data: bytes) -> dict:
        import cv2
        import numpy as np
        from PIL import Image, ImageOps

        start = time.perf_counter()
        source = decode_image(data, upload=True)
        orig_w, orig_h = source.size
        original = np.asarray(source.convert("RGB"))
        gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY)
        if min(orig_w, orig_h) < self.min_side or cv2.Laplacian(gray, cv2.CV_64F).var() < self.min_sharpness:
            raise ContentFailure("imagen_ilegible")

        dct = cv2.dct(cv2.resize(gray, (32, 32)).astype(np.float32))[:8, :8].flatten()
        median = np.median(dct[1:])
        bits = dct > median
        perceptual = f"{sum(int(bit) << (63 - idx) for idx, bit in enumerate(bits)):016x}"
        durations = {"E1": round((time.perf_counter() - start) * 1000.0, 3)}

        start = time.perf_counter()
        exif_orient = source.getexif().get(274, 1)
        transform = np.array(orientation_matrix(exif_orient, orig_w, orig_h), dtype=np.float64).reshape(3, 3)
        oriented_pil = ImageOps.exif_transpose(source).convert("RGB")
        # Enforce <= 4 MP cap cleanly while updating toOriginal transform.
        if oriented_pil.width * oriented_pil.height > MAX_PIXELS:
            scale = (MAX_PIXELS / (oriented_pil.width * oriented_pil.height)) ** 0.5
            new_w = max(2, int(oriented_pil.width * scale))
            new_h = max(2, int(oriented_pil.height * scale))
            sx = oriented_pil.width / float(new_w)
            sy = oriented_pil.height / float(new_h)
            oriented_pil = oriented_pil.resize((new_w, new_h), Image.Resampling.LANCZOS)
            transform = transform @ np.array([[sx, 0.0, 0.0], [0.0, sy, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)

        image = np.asarray(oriented_pil).copy()
        h, w = image.shape[:2]
        edges = cv2.Canny(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        flags = ["exif_fallback"]
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:10]:
            polygon = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
            if len(polygon) != 4 or not cv2.isContourConvex(polygon) or cv2.contourArea(polygon) < 0.2 * w * h:
                continue
            points = polygon.reshape(4, 2).astype(np.float32)
            sums, diffs = points.sum(axis=1), np.diff(points, axis=1).flatten()
            ordered = np.array(
                [points[sums.argmin()], points[diffs.argmin()], points[sums.argmax()], points[diffs.argmax()]],
                dtype=np.float32,
            )
            if len({tuple(pt) for pt in ordered}) != 4:
                continue
            a, b, c, d = ordered
            target_w = max(2, int(max(np.linalg.norm(a - b), np.linalg.norm(c - d))))
            target_h = max(2, int(max(np.linalg.norm(a - d), np.linalg.norm(b - c))))
            if target_w * target_h > MAX_PIXELS:
                scale = (MAX_PIXELS / (target_w * target_h)) ** 0.5
                target_w, target_h = max(2, int(target_w * scale)), max(2, int(target_h * scale))
            forward = cv2.getPerspectiveTransform(
                ordered,
                np.float32([[0, 0], [target_w - 1, 0], [target_w - 1, target_h - 1], [0, target_h - 1]]),
            )
            image = cv2.warpPerspective(image, forward, (target_w, target_h), borderValue=(255, 255, 255))
            transform = transform @ np.linalg.inv(forward)
            flags = ["perspective_corrected"]
            break

        # Fresh PNG never carries EXIF/GPS metadata.
        out_buf = io.BytesIO()
        Image.fromarray(image).save(out_buf, "PNG")
        durations["E2"] = round((time.perf_counter() - start) * 1000.0, 3)

        start = time.perf_counter()
        payloads = []
        try:
            ok, values, _, _ = cv2.QRCodeDetector().detectAndDecodeMulti(cv2.cvtColor(original, cv2.COLOR_RGB2BGR))
            if ok:
                payloads = [v for v in values if v][:20]
        except Exception:
            pass  # QR is optional and never fails E3.
        durations["E3"] = round((time.perf_counter() - start) * 1000.0, 3)

        return {
            "image": base64.b64encode(out_buf.getvalue()).decode("ascii"),
            "width": int(image.shape[1]),
            "height": int(image.shape[0]),
            "geometry": {"width": orig_w, "height": orig_h, "toOriginal": transform.flatten().tolist()},
            "perceptualHash": perceptual,
            "qrPayloads": payloads,
            "flags": flags,
            "durations": durations,
            "peakRamBytes": peak_rss_bytes(),
        }

    def _decode_bgr(self, data: bytes):
        import numpy as np
        from PIL import Image

        img = decode_image(data, upload=False).convert("RGB")
        orig_w, orig_h = img.size
        sx, sy = 1.0, 1.0
        if orig_w * orig_h > MAX_PIXELS:
            scale = (MAX_PIXELS / (orig_w * orig_h)) ** 0.5
            new_w, new_h = max(2, int(orig_w * scale)), max(2, int(orig_h * scale))
            sx, sy = orig_w / float(new_w), orig_h / float(new_h)
            img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        w, h = img.size
        bgr = np.asarray(img)[:, :, ::-1].copy()
        return bgr, w, h, (sx, sy)

    @staticmethod
    def _compose_scale(sx: float, sy: float, mat: tuple[float, ...]) -> list[float]:
        if sx == 1.0 and sy == 1.0:
            return list(mat)
        return [
            sx * mat[0], sx * mat[1], sx * mat[2],
            sy * mat[3], sy * mat[4], sy * mat[5],
            mat[6], mat[7], mat[8],
        ]

    def extract(self, data: bytes) -> dict:
        bgr, w, h, (sx, sy) = self._decode_bgr(data)
        doc = self._get_ocr().extract_bgr(bgr, w, h)
        lines = [
            {"line_id": reg["line_id"], "text": reg["text"], "box": reg["polygon"], "score": reg["score"]}
            for reg in doc.regions
        ]
        return {
            "lines": lines,
            "modelVersion": f"{doc.ocr_runtime};{doc.ocr_models}",
            "rotationAppliedDeg": doc.rotation_applied_deg,
            "rotationToPrepared": self._compose_scale(sx, sy, doc.rotation_to_prepared),
            "peakRamBytes": doc.peak_rss_bytes,
        }

    def extract_and_parse(self, data: bytes, *, country: str = "AR", ocr_min_score: float = 0.60) -> dict:
        bgr, w, h, (sx, sy) = self._decode_bgr(data)
        doc = self._get_ocr().extract_bgr(bgr, w, h)
        currency, scale = COUNTRY_CURRENCY.get(country, ("ARS", 2))
        t_e5 = time.perf_counter()
        extraction, physical_lines = project_receipt_and_lines(
            list(doc.regions),
            country=country,
            currency=currency,
            scale=scale,
            ocr_min_score=ocr_min_score,
        )
        e5_ms = round((time.perf_counter() - t_e5) * 1000.0, 3)
        return {
            "lines": physical_lines,
            "extraction": extraction,
            "rotationAppliedDeg": doc.rotation_applied_deg,
            "rotationToPrepared": self._compose_scale(sx, sy, doc.rotation_to_prepared),
            "ocrRuntime": doc.ocr_runtime,
            "ocrModels": doc.ocr_models,
            "parserVersion": extraction["tier0"]["version"],
            "durations": {"E4": doc.elapsed_ms, "E5": e5_ms},
            "workingRamBytes": current_rss_bytes(),
            "peakRamBytes": peak_rss_bytes(),
        }


def main() -> int:
    pipeline = WorkerPipeline(
        models_dir=os.environ.get("OCR_MODELS_DIR"),
        min_side=int(os.environ.get("OCR_MIN_SIDE", "600")),
        min_sharpness=float(os.environ.get("OCR_MIN_SHARPNESS", "100")),
        intra_threads=int(os.environ.get("OCR_THREADS", "2")),
    )
    while True:
        raw_line = sys.stdin.buffer.readline(48 * 1024 * 1024 + 1)
        if not raw_line:
            return 0
        try:
            if len(raw_line) > 48 * 1024 * 1024 or not raw_line.endswith(b"\n"):
                return 2
            request = json.loads(raw_line)
            mode = request.get("mode")
            data = base64.b64decode(request["image"], validate=True)
            with quiet_runtime():
                if mode == "prepare":
                    result = pipeline.prepare(data)
                elif mode == "extract":
                    result = pipeline.extract(data)
                elif mode == "extract_and_parse":
                    country = str(request.get("country") or "AR")
                    min_score = float(request.get("ocrMinScore", 0.60))
                    result = pipeline.extract_and_parse(data, country=country, ocr_min_score=min_score)
                else:
                    raise ValueError("invalid_mode")
            response = {"ok": True, "value": result}
        except ContentFailure as err:
            response = {"ok": False, "code": str(err)}
        except WorkerError as err:
            response = {"ok": False, "code": err.code}
        except Exception:
            response = {"ok": False, "code": "ocr_unavailable"}
        print(json.dumps(response, ensure_ascii=True, allow_nan=False), flush=True)
        request = data = result = response = raw_line = None


if __name__ == "__main__":
    raise SystemExit(main())
