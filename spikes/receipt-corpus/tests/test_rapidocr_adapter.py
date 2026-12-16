import hashlib
import os
from pathlib import Path
import socket
import tempfile
import unittest


class RapidOCRAdapterTests(unittest.TestCase):
    def test_verify_onnx_models_accepts_exact_pins_and_rejects_missing_or_tampered(self):
        from receipt_lab.rapidocr_adapter import verify_onnx_models
        from receipt_lab.workspace import LabError

        with tempfile.TemporaryDirectory(prefix="tuki-onnx-pin-") as scratch:
            mdir = Path(scratch) / "models"
            mdir.mkdir()
            det_bytes = b"fake-det-onnx-payload"
            rec_bytes = b"fake-rec-onnx-payload"
            (mdir / "det.onnx").write_bytes(det_bytes)
            (mdir / "rec.onnx").write_bytes(rec_bytes)
            manifest = {
                "detection": {
                    "filename": "det.onnx",
                    "bytes": len(det_bytes),
                    "sha256": hashlib.sha256(det_bytes).hexdigest(),
                },
                "recognition": {
                    "filename": "rec.onnx",
                    "bytes": len(rec_bytes),
                    "sha256": hashlib.sha256(rec_bytes).hexdigest(),
                },
            }

            verified = verify_onnx_models(mdir, manifest=manifest)
            self.assertEqual(verified["detection"], mdir / "det.onnx")
            self.assertEqual(verified["recognition"], mdir / "rec.onnx")

            # Tampered recognition bytes must fail closed.
            (mdir / "rec.onnx").write_bytes(b"corrupted-payload-xyz")
            with self.assertRaises(LabError) as err:
                verify_onnx_models(mdir, manifest=manifest)
            self.assertEqual(err.exception.code, "model_integrity_failed")

            # Missing detection file must fail closed.
            (mdir / "det.onnx").unlink()
            with self.assertRaises(LabError) as err2:
                verify_onnx_models(mdir, manifest=manifest)
            self.assertEqual(err2.exception.code, "model_missing")

    def test_network_offline_guard_blocks_sockets_and_restores_cleanly(self):
        from receipt_lab.rapidocr_adapter import python_network_offline
        from receipt_lab.workspace import LabError

        orig_connect = socket.create_connection
        with python_network_offline():
            with self.assertRaises(LabError) as err:
                socket.create_connection(("example.com", 443), timeout=1)
            self.assertEqual(err.exception.code, "network_disabled")
        self.assertIs(socket.create_connection, orig_connect)

    def test_decode_raster_enforces_limits_and_downscales_over_pixel_cap(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed in this Python environment")

        from receipt_lab.rapidocr_adapter import decode_safe_bgr
        from receipt_lab.workspace import LabError

        with tempfile.TemporaryDirectory(prefix="tuki-decode-test-") as scratch:
            root = Path(scratch)
            bad = root / "bad.txt"
            bad.write_text("not an image")
            with self.assertRaises(LabError) as err:
                decode_safe_bgr(bad)
            self.assertEqual(err.exception.code, "invalid_input")

            # Oversized image (2500x2000 = 5 MP) must downscale cleanly under 1_000_000 px cap.
            big = root / "big.png"
            Image.new("RGB", (2500, 2000), (255, 255, 255)).save(big, "PNG")
            bgr, w, h = decode_safe_bgr(big, max_pixels=1_000_000)
            self.assertLessEqual(w * h, 1_000_000)
            self.assertEqual(bgr.shape[:2], (h, w))

    def test_engine_extract_and_parse_with_injected_backend_returns_immutable_ocr_doc(self):
        from types import SimpleNamespace
        from receipt_lab.rapidocr_adapter import RapidOCREngine

        fake_out = SimpleNamespace(
            boxes=[
                [[30.0, 30.0], [320.0, 30.0], [320.0, 54.0], [30.0, 54.0]],
                [[30.0, 90.0], [260.0, 90.0], [260.0, 114.0], [30.0, 114.0]],
                [[540.0, 90.0], [660.0, 90.0], [660.0, 114.0], [540.0, 114.0]],
                [[30.0, 150.0], [140.0, 150.0], [140.0, 174.0], [30.0, 174.0]],
                [[540.0, 150.0], [660.0, 150.0], [660.0, 174.0], [540.0, 174.0]],
            ],
            txts=("SUPERMERCADO PRUEBA S.A.", "YERBA MATE 500G", "4.200,00", "TOTAL", "4.200,00"),
            scores=(0.98, 0.96, 0.99, 0.99, 0.99),
        )
        engine = RapidOCREngine(
            models_dir=None,
            engine_factory=lambda: (lambda _bgr: fake_out),
            decoder=lambda _path, max_pixels: (object(), 700, 220),
        )
        doc = engine.extract(Path("synthetic.png"))
        self.assertEqual(doc.width, 700)
        self.assertEqual(doc.height, 220)
        self.assertEqual(len(doc.regions), 5)
        self.assertEqual(doc.regions[0]["region_id"], "r0")

        parsed = engine.extract_and_parse(Path("synthetic.png"))
        self.assertEqual(parsed["prediction"]["status"], "accepted")
        self.assertEqual(parsed["prediction"]["totalAtomic"], "420000")
        self.assertEqual(len(parsed["prediction"]["items"]), 1)


if __name__ == "__main__":
    unittest.main()
