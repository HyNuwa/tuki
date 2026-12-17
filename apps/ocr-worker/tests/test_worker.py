import base64
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))


def _box(text, x0, y0, x1, y1, score=0.98, line_id=None):
    item = {
        "text": text,
        "score": score,
        "polygon": [[float(x0), float(y0)], [float(x1), float(y0)], [float(x1), float(y1)], [float(x0), float(y1)]],
    }
    if line_id is not None:
        item["line_id"] = line_id
    return item


class TicketProjectorAndWorkerTests(unittest.TestCase):
    def test_rotation_to_prepared_is_exact_inverse_of_np_rot90(self):
        import numpy as np
        from tuki_ocr.rapidocr_engine import rotation_to_prepared

        w, h = 640, 480
        # Build coordinate grid where pixel (y, x) encodes (x, y).
        src = np.zeros((h, w, 2), dtype=np.int32)
        src[:, :, 0] = np.arange(w)[None, :]
        src[:, :, 1] = np.arange(h)[:, None]

        # Test all 4 orientations: 0 (k=0), 90 CW (k=3), 180 (k=2), 270 CW (k=1).
        for deg, k in ((0, 0), (90, 3), (180, 2), (270, 1)):
            rot = np.rot90(src, k=k)
            rh, rw = rot.shape[:2]
            mat = np.array(rotation_to_prepared(deg, w, h), dtype=np.float64).reshape(3, 3)
            for rx, ry in ((0, 0), (rw - 1, 0), (rw - 1, rh - 1), (0, rh - 1), (rw // 3, rh // 2)):
                exp_x, exp_y = int(rot[ry, rx, 0]), int(rot[ry, rx, 1])
                mapped = mat @ np.array([float(rx), float(ry), 1.0])
                got_x, got_y = mapped[0] / mapped[2], mapped[1] / mapped[2]
                self.assertAlmostEqual(got_x, exp_x, places=6, msg=f"deg={deg} rx={rx} ry={ry}")
                self.assertAlmostEqual(got_y, exp_y, places=6, msg=f"deg={deg} rx={rx} ry={ry}")

    def test_project_argentine_receipt_extracts_ticket_v1_header_items_discounts_tax_and_tender(self):
        from tuki_ocr.ticket_projector import extract_ticket_envelope

        regions = [
            _box("SUPERMERCADO MODELO S.A.", 40, 20, 420, 44, line_id="L1"),
            _box("CUIT: 30-70912345-6", 40, 50, 320, 74, line_id="L2"),
            _box("Domicilio: Av. Rivadavia 1234", 40, 80, 420, 104, line_id="L3"),
            _box("Inicio de Actividades: 01/11/2005", 40, 110, 420, 134, line_id="L4"),
            _box("FACTURA B  NRO 0004-00012345", 40, 140, 460, 164, line_id="L5"),
            _box("Fecha: 14/12/2026 Hora: 18:42:10", 40, 170, 460, 194, line_id="L6"),
            _box("LECHE ENTERA 1L (21,00)", 40, 220, 360, 244, line_id="L7"),
            _box("2 x 1.500,00", 40, 250, 220, 274, line_id="L8"),
            _box("3.000,00", 540, 250, 660, 274, line_id="L9"),
            _box("DESC. PROMO 10%", 40, 280, 260, 304, line_id="L10"),
            _box("-300,00", 550, 280, 660, 304, line_id="L11"),
            _box("SUBTOTAL", 40, 320, 180, 344, line_id="L12"),
            _box("3.000,00", 540, 320, 660, 344, line_id="L13"),
            _box("TOTAL", 40, 354, 150, 378, line_id="L14"),
            _box("2.700,00", 540, 354, 660, 378, line_id="L15"),
            _box("IVA Contenido", 40, 390, 240, 414, line_id="L16"),
            _box("468,60", 560, 390, 660, 414, line_id="L17"),
            _box("VISA DEBITO", 40, 426, 220, 450, line_id="L18"),
            _box("2.700,00", 540, 426, 660, 450, line_id="L19"),
            _box("CAE: 76501234567890", 40, 462, 320, 486, line_id="L20"),
        ]

        env = extract_ticket_envelope(regions, country="AR", currency="ARS", scale=2)
        t = env["ticket"]
        t0 = env["tier0"]

        self.assertEqual(t0["estado"], "accepted")
        self.assertEqual(t0["es_solo_pago"], False)
        self.assertEqual(t0["motivos_abstencion"], [])
        self.assertEqual(t["comercio"]["razon_social"], "SUPERMERCADO MODELO S.A.")
        self.assertEqual(t["comercio"]["id_fiscal"], "30-70912345-6")
        self.assertEqual(t["comercio"]["domicilio"], "Av. Rivadavia 1234")
        # Must pick receipt date (14/12/2026), NEVER "Inicio de Actividades: 01/11/2005".
        self.assertEqual(t["comprobante"]["fecha"], "14/12/2026")
        self.assertEqual(t["comprobante"]["hora"], "18:42:10")
        self.assertEqual(t["comprobante"]["tipo"], "FACTURA")
        self.assertEqual(t["comprobante"]["letra"], "B")
        self.assertEqual(t["comprobante"]["punto_venta"], "0004")
        self.assertEqual(t["comprobante"]["numero"], "00012345")
        self.assertEqual(t["comprobante"]["codigo_autorizacion"], "76501234567890")
        self.assertEqual(len(t["items"]), 1)
        self.assertEqual(t["items"][0]["descripcion"], "LECHE ENTERA 1L")
        self.assertEqual(t["items"][0]["cantidad"], "2")
        self.assertEqual(t["items"][0]["precio_unitario"], "1.500,00")
        self.assertEqual(t["items"][0]["importe"], "3.000,00")
        self.assertEqual(t["totales"]["subtotal"], "3.000,00")
        self.assertEqual(t["totales"]["descuentos"], "300,00")
        self.assertEqual(t["totales"]["total"], "2.700,00")
        self.assertEqual(t["totales"]["impuestos"], [{"nombre": "IVA Contenido", "importe": "468,60"}])
        self.assertEqual(t["pago"]["forma"], "VISA DEBITO")
        self.assertEqual(len(t0["descuentos_detalle"]), 1)
        self.assertEqual(t0["descuentos_detalle"][0]["contabilidad"], "deduct_from_items")
        self.assertEqual(t0["descuentos_detalle"][0]["importe_atomico"], "30000")

    def test_project_maps_payment_only_and_unknown_discount_to_domain_blocking_reasons(self):
        from tuki_ocr.ticket_projector import extract_ticket_envelope

        pay_only = [
            _box("COMPROBANTE DE PAGO - NO ES COMPRA", 40, 20, 480, 44, line_id="L1"),
            _box("MERCADO PAGO QR", 40, 60, 280, 84, line_id="L2"),
            _box("4.000,00", 540, 60, 660, 84, line_id="L3"),
        ]
        env_pay = extract_ticket_envelope(pay_only, country="AR")
        self.assertEqual(env_pay["tier0"]["estado"], "rejected_non_purchase")
        self.assertTrue(env_pay["tier0"]["es_solo_pago"])
        self.assertIn("no_es_compra", env_pay["tier0"]["motivos_abstencion"])
        self.assertEqual(env_pay["ticket"]["items"], [])

        amb_disc = [
            _box("COMERCIO PRUEBA S.A.", 40, 20, 360, 44, line_id="L1"),
            _box("YERBA 500G", 40, 70, 240, 94, line_id="L2"),
            _box("1.500,00", 540, 70, 660, 94, line_id="L3"),
            _box("PROMO CLUB", 40, 110, 240, 134, line_id="L4"),
            _box("200,00", 560, 110, 660, 134, line_id="L5"),
            _box("TOTAL", 40, 150, 160, 174, line_id="L6"),
            _box("1.300,00", 540, 150, 660, 174, line_id="L7"),
        ]
        env_amb = extract_ticket_envelope(amb_disc, country="AR")
        self.assertEqual(env_amb["tier0"]["estado"], "needs_review")
        self.assertIn("descuento_ambiguo", env_amb["tier0"]["motivos_abstencion"])
        # Unknown discount must NOT be added into totales.descuentos.
        self.assertEqual(env_amb["ticket"]["totales"]["descuentos"], "")

    def test_worker_prepare_and_extract_and_parse_with_injected_engine(self):
        from PIL import Image, ImageDraw
        from worker_cli import WorkerPipeline

        # Build a sharp synthetic receipt image >= 600 px wide so E1 passes cleanly.
        img = Image.new("RGB", (700, 900), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        for y in range(40, 860, 32):
            draw.rectangle((40, y, 660, y + 12), fill=(20, 20, 20))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        png_bytes = buf.getvalue()

        fake_out = SimpleNamespace(
            boxes=[
                [[40.0, 30.0], [380.0, 30.0], [380.0, 54.0], [40.0, 54.0]],
                [[40.0, 90.0], [280.0, 90.0], [280.0, 114.0], [40.0, 114.0]],
                [[540.0, 90.0], [660.0, 90.0], [660.0, 114.0], [540.0, 114.0]],
                [[40.0, 150.0], [160.0, 150.0], [160.0, 174.0], [40.0, 174.0]],
                [[540.0, 150.0], [660.0, 150.0], [660.0, 174.0], [540.0, 174.0]],
            ],
            txts=("COMERCIO PRUEBA S.A.", "YERBA MATE 500G", "4.200,00", "TOTAL", "4.200,00"),
            scores=(0.98, 0.96, 0.99, 0.99, 0.99),
        )
        pipe = WorkerPipeline(min_side=600, min_sharpness=50.0, engine_factory=lambda: (lambda _bgr: fake_out))
        prep = pipe.prepare(png_bytes)
        self.assertEqual(prep["width"], 700)
        self.assertEqual(prep["height"], 900)
        self.assertEqual(len(prep["geometry"]["toOriginal"]), 9)
        self.assertEqual(len(prep["perceptualHash"]), 16)

        prepped_bytes = base64.b64decode(prep["image"])
        res = pipe.extract_and_parse(prepped_bytes, country="AR")
        self.assertEqual(res["rotationAppliedDeg"], 0)
        self.assertEqual(len(res["rotationToPrepared"]), 9)
        # 5 raw boxes cluster into 3 physical receipt rows: header, item+amount, TOTAL+amount.
        self.assertEqual(len(res["lines"]), 3)
        self.assertEqual(res["lines"][0]["text"], "COMERCIO PRUEBA S.A.")
        self.assertEqual(res["lines"][1]["text"], "YERBA MATE 500G 4.200,00")
        self.assertEqual(res["lines"][2]["text"], "TOTAL 4.200,00")
        self.assertEqual(len(res["lines"][2]["characters"]), 2)
        self.assertEqual(res["extraction"]["tier0"]["estado"], "accepted")
        self.assertEqual(res["extraction"]["ticket"]["totales"]["total"], "4.200,00")
        self.assertEqual(res["extraction"]["ticket"]["items"][0]["importe"], "4.200,00")

    def test_date_projector_rejects_three_digit_year_artifacts(self):
        from tuki_ocr.ticket_projector import extract_ticket_envelope

        regions = [
            _box("COMERCIO PRUEBA S.A.", 40, 20, 360, 44, line_id="L1"),
            _box("Fecha: 14/12/202", 40, 50, 260, 74, line_id="L2"),
            _box("YERBA 500G", 40, 100, 240, 124, line_id="L3"),
            _box("1.500,00", 540, 100, 660, 124, line_id="L4"),
            _box("TOTAL", 40, 140, 160, 164, line_id="L5"),
            _box("1.500,00", 540, 140, 660, 164, line_id="L6"),
        ]
        env = extract_ticket_envelope(regions, country="AR")
        self.assertEqual(env["ticket"]["comprobante"]["fecha"], "")

    def test_left_aligned_short_receipt_under_wide_banner_parses_all_items_and_total(self):
        from tuki_ocr.ticket_projector import extract_ticket_envelope

        regions = [
            _box("TUKI / PRUEBA", 40, 20, 260, 44, line_id="L1"),
            _box("EJEMPLO SINTETICO - SIN VALOR FISCAL", 40, 54, 660, 78, line_id="L2"),
            _box("2 x 1.250,00 LECHE 2.500,00", 40, 100, 520, 124, line_id="L3"),
            _box("1 x 850,00 PAN 850,00", 40, 136, 400, 160, line_id="L4"),
            _box("TOTAL 3.350,00", 40, 180, 280, 204, line_id="L5"),
        ]
        env = extract_ticket_envelope(regions, country="AR")
        self.assertEqual(env["tier0"]["estado"], "accepted")
        self.assertEqual(len(env["ticket"]["items"]), 2)
        self.assertEqual(env["ticket"]["items"][0]["importe"], "2.500,00")
        self.assertEqual(env["ticket"]["items"][1]["importe"], "850,00")
        self.assertEqual(env["ticket"]["totales"]["total"], "3.350,00")

    def test_verify_onnx_models_and_offline_socket_guard(self):
        import socket
        from tuki_ocr.rapidocr_engine import WorkerError, python_network_offline, verify_onnx_models

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(WorkerError) as cm:
                verify_onnx_models(root)
            self.assertEqual(cm.exception.code, "model_missing")

            fake_manifest = {
                "detection": {
                    "name": "det",
                    "filename": "det.onnx",
                    "bytes": 4,
                    "sha256": hashlib.sha256(b"ABCD").hexdigest(),
                },
            }
            (root / "det.onnx").write_bytes(b"ABCD")
            resolved = verify_onnx_models(root, manifest=fake_manifest)
            self.assertEqual(resolved["detection"], root / "det.onnx")

            # Tamper 1 byte -> model_integrity_failed.
            (root / "det.onnx").write_bytes(b"ABCE")
            with self.assertRaises(WorkerError) as cm_tamper:
                verify_onnx_models(root, manifest=fake_manifest)
            self.assertEqual(cm_tamper.exception.code, "model_integrity_failed")

        with python_network_offline():
            with self.assertRaises(WorkerError) as cm_net:
                socket.create_connection(("127.0.0.1", 80), timeout=1)
            self.assertEqual(cm_net.exception.code, "network_disabled")

    def test_worker_cli_subprocess_json_lines_protocol_with_zero_stderr(self):
        import os
        import subprocess
        from PIL import Image, ImageDraw

        # Build valid sharp image and tiny blurry image.
        sharp = Image.new("RGB", (700, 900), (255, 255, 255))
        draw = ImageDraw.Draw(sharp)
        for y in range(40, 860, 28):
            draw.rectangle((40, y, 660, y + 10), fill=(15, 15, 15))
        buf_sharp = io.BytesIO()
        sharp.save(buf_sharp, "PNG")

        tiny = Image.new("RGB", (100, 100), (200, 200, 200))
        buf_tiny = io.BytesIO()
        tiny.save(buf_tiny, "PNG")

        requests = [
            json.dumps({"mode": "prepare", "image": base64.b64encode(b"not-an-image").decode("ascii")}),
            json.dumps({"mode": "prepare", "image": base64.b64encode(buf_tiny.getvalue()).decode("ascii")}),
            json.dumps({"mode": "prepare", "image": base64.b64encode(buf_sharp.getvalue()).decode("ascii")}),
            json.dumps({"mode": "extract_and_parse", "image": base64.b64encode(buf_sharp.getvalue()).decode("ascii"), "country": "AR"}),
        ]
        env = {**os.environ, "OCR_MODELS_DIR": "", "OCR_MIN_SIDE": "600", "OCR_MIN_SHARPNESS": "50"}
        proc = subprocess.run(
            [sys.executable, "-B", str(WORKER_ROOT / "worker_cli.py")],
            input=("\n".join(requests) + "\n").encode("utf-8"),
            capture_output=True,
            env=env,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(proc.stderr, b"")
        lines = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0], {"ok": False, "code": "archivo_invalido"})
        self.assertEqual(lines[1], {"ok": False, "code": "imagen_ilegible"})
        self.assertTrue(lines[2]["ok"])
        self.assertEqual(lines[2]["value"]["width"], 700)
        self.assertEqual(lines[3], {"ok": False, "code": "model_missing"})


if __name__ == "__main__":
    unittest.main()
