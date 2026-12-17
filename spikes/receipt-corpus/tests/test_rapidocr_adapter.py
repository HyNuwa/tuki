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
        self.assertEqual(parsed["ocr"]["rotationAppliedDeg"], 0)

    def test_auto_rotate_recovers_sideways_and_upside_down_while_skipping_retries_when_upright(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not installed in this Python environment")

        from types import SimpleNamespace
        from receipt_lab.rapidocr_adapter import RapidOCREngine

        upright_out = SimpleNamespace(
            boxes=[
                [[30.0, 30.0], [320.0, 30.0], [320.0, 54.0], [30.0, 54.0]],
                [[30.0, 90.0], [260.0, 90.0], [260.0, 114.0], [30.0, 114.0]],
                [[540.0, 90.0], [660.0, 90.0], [660.0, 114.0], [540.0, 114.0]],
                [[30.0, 150.0], [140.0, 150.0], [140.0, 174.0], [30.0, 174.0]],
                [[540.0, 150.0], [660.0, 150.0], [660.0, 174.0], [540.0, 174.0]],
            ],
            txts=("SUPERMERCADO PRUEBA S.A.", "YERBA MATE 500G", "4.200,00", "TOTAL", "4.200,00"),
            scores=(0.98, 0.97, 0.99, 0.99, 0.99),
        )
        sideways_out = SimpleNamespace(
            boxes=[
                [[30.0, 30.0], [54.0, 30.0], [54.0, 260.0], [30.0, 260.0]],
                [[90.0, 30.0], [114.0, 30.0], [114.0, 240.0], [90.0, 240.0]],
                [[150.0, 30.0], [174.0, 30.0], [174.0, 200.0], [150.0, 200.0]],
                [[210.0, 30.0], [234.0, 30.0], [234.0, 190.0], [210.0, 190.0]],
            ],
            txts=("GARBLED1", "GARBLED2", "GARBLED3", "GARBLED4"),
            scores=(0.72, 0.70, 0.68, 0.71),
        )
        upside_down_out = SimpleNamespace(
            boxes=upright_out.boxes,
            txts=("INV1", "INV2", "INV3", "INV4", "INV5"),
            scores=(0.66, 0.68, 0.65, 0.67, 0.69),
        )

        # Tag corner pixel [0, 0, 0] to distinguish 0/90/180/270 rotations deterministically.
        # Top-left pixel of upright image has marker=10.
        upright_arr = np.zeros((220, 700, 3), dtype=np.uint8)
        upright_arr[0, 0, 0] = 10

        # Case 1: Upright image -> zero retries (single call).
        calls_1 = []

        def fake_upright(arr):
            calls_1.append(arr.shape)
            return upright_out

        eng1 = RapidOCREngine(
            models_dir=None,
            engine_factory=lambda: fake_upright,
            decoder=lambda _p, _m: (upright_arr.copy(), 700, 220),
        )
        doc1 = eng1.extract(Path("upright.png"))
        self.assertEqual(len(calls_1), 1)
        self.assertEqual(doc1.rotation_applied_deg, 0)

        # Case 2: Sideways image (rotated 90 CW from upright, so 270 CW restores upright).
        sideways_arr = np.ascontiguousarray(np.rot90(upright_arr, k=3))
        calls_2 = []

        def fake_sideways(arr):
            calls_2.append(arr.shape)
            if arr.shape[:2] == (700, 220):
                return sideways_out
            if int(arr[0, 0, 0]) == 10:
                return upright_out
            return upside_down_out

        eng2 = RapidOCREngine(
            models_dir=None,
            engine_factory=lambda: fake_sideways,
            decoder=lambda _p, _m: (sideways_arr.copy(), 220, 700),
        )
        parsed2 = eng2.extract_and_parse(Path("sideways.png"))
        self.assertEqual(len(calls_2), 3)  # initial + 90 CW + 270 CW
        self.assertEqual(parsed2["ocr"]["rotationAppliedDeg"], 270)
        self.assertEqual(parsed2["ocr"]["width"], 700)
        self.assertEqual(parsed2["ocr"]["height"], 220)
        self.assertEqual(parsed2["prediction"]["status"], "accepted")
        self.assertEqual(parsed2["prediction"]["totalAtomic"], "420000")

        # Case 3: Upside-down 180 image -> single 180 retry recovers upright.
        inv_arr = np.ascontiguousarray(np.rot90(upright_arr, k=2))
        calls_3 = []

        def fake_inv(arr):
            calls_3.append(int(arr[0, 0, 0]))
            return upright_out if int(arr[0, 0, 0]) == 10 else upside_down_out

        eng3 = RapidOCREngine(
            models_dir=None,
            engine_factory=lambda: fake_inv,
            decoder=lambda _p, _m: (inv_arr.copy(), 700, 220),
        )
        doc3 = eng3.extract(Path("upsidedown.png"))
        self.assertEqual(len(calls_3), 2)
        self.assertEqual(doc3.rotation_applied_deg, 180)

        # Case 4: Sideways photo where RapidOCR reports high recognition score (~0.985) on vertical
        # boxes (med_wh < 0.70) while upright 270 CW reports 0.978 and upside-down 90 CW reports 0.68.
        high_conf_sideways = SimpleNamespace(
            boxes=sideways_out.boxes,
            txts=sideways_out.txts,
            scores=(0.985, 0.986, 0.984, 0.985),
        )
        upright_978 = SimpleNamespace(
            boxes=upright_out.boxes,
            txts=upright_out.txts,
            scores=(0.978, 0.977, 0.979, 0.978, 0.978),
        )

        def fake_high_conf_sideways(arr):
            if arr.shape[:2] == (700, 220):
                return high_conf_sideways
            if int(arr[0, 0, 0]) == 10:
                return upright_978
            return upside_down_out

        eng_hc = RapidOCREngine(
            models_dir=None,
            engine_factory=lambda: fake_high_conf_sideways,
            decoder=lambda _p, _m: (sideways_arr.copy(), 220, 700),
        )
        doc_hc = eng_hc.extract(Path("sideways_high_conf.png"))
        self.assertEqual(doc_hc.rotation_applied_deg, 270)
        self.assertEqual(doc_hc.width, 700)
        self.assertEqual(doc_hc.height, 220)

        # Case 5: auto_rotate=False disables retries even when boxes are sideways.
        calls_4 = []
        eng4 = RapidOCREngine(
            models_dir=None,
            auto_rotate=False,
            engine_factory=lambda: (lambda arr: (calls_4.append(arr.shape) or sideways_out)),
            decoder=lambda _p, _m: (sideways_arr.copy(), 220, 700),
        )
        doc4 = eng4.extract(Path("sideways_off.png"))
        self.assertEqual(len(calls_4), 1)
        self.assertEqual(doc4.rotation_applied_deg, 0)


if __name__ == "__main__":
    unittest.main()
