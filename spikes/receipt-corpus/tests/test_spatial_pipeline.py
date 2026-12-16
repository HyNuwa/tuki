import json
import math
import os
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class UnlabeledGeneratorTests(unittest.TestCase):
    def test_plan_covers_eight_label_free_families_and_exact_accounting(self):
        from receipt_lab.unlabeled_gen import FAMILIES, build_unlabeled_plan

        plan = build_unlabeled_plan(count=32, seed=42, batch_index=0)
        self.assertEqual(len(plan), 32)
        self.assertEqual(len({s["group_id"] for s in plan}), 16)
        self.assertEqual(set(s["family"] for s in plan), set(FAMILIES))
        self.assertEqual(set(s["variant"] for s in plan), {"clean", "perturbed"})
        # Never touch or claim the reserved synthetic test split.
        self.assertTrue(set(s["split"] for s in plan).issubset({"train", "dev"}))

        has_pkg_rounding = False
        has_vat_tag = False
        has_ley_27743 = False
        has_deduct_disc = False
        has_info_or_included_disc = False
        has_payment_only = False
        has_missing_total = False

        for sample in plan:
            tx = sample["transaction"]
            if tx["document_kind"] == "payment_only":
                has_payment_only = True
                self.assertFalse(sample["expect_accept"])
                self.assertEqual(tx["items"], [])
                continue

            item_sum = sum((Decimal(i["line_amount"]) for i in tx["items"]), Decimal(0))
            deduct_sum = sum(
                (Decimal(d["amount"]) for d in tx["discounts"] if d["accounting"] == "deduct_from_items"),
                Decimal(0),
            )
            self.assertEqual(item_sum - deduct_sum, Decimal(tx["total"]))

            if sample["missing_total"]:
                has_missing_total = True
                self.assertFalse(sample["expect_accept"])
            else:
                self.assertTrue(sample["expect_accept"])

            for item in tx["items"]:
                if item.get("package_rounding"):
                    has_pkg_rounding = True
                    q, u, a = Decimal(item["quantity"]), Decimal(item["unit_price"]), Decimal(item["line_amount"])
                    self.assertNotEqual((q * u).quantize(Decimal("0.01")), a)
                if item.get("vat_rate_tag"):
                    has_vat_tag = True
            for disc in tx["discounts"]:
                if disc["accounting"] == "deduct_from_items":
                    has_deduct_disc = True
                if disc["accounting"] in {"already_in_items", "informational"}:
                    has_info_or_included_disc = True
            if tx.get("ley_27743"):
                has_ley_27743 = True

        self.assertTrue(has_pkg_rounding)
        self.assertTrue(has_vat_tag)
        self.assertTrue(has_ley_27743)
        self.assertTrue(has_deduct_disc)
        self.assertTrue(has_info_or_included_disc)
        self.assertTrue(has_payment_only)
        self.assertTrue(has_missing_total)

    def test_layout_lines_have_no_synthetic_item_prefixes(self):
        from receipt_lab.unlabeled_gen import build_unlabeled_plan, layout_document

        plan = build_unlabeled_plan(count=32, seed=42, batch_index=0)
        forbidden_prefixes = ("CANT ", "CANTIDAD ", "PESO KG ", "PRECIO UNIT ", "IMPORTE ")
        for sample in plan:
            doc = layout_document(sample)
            self.assertTrue(doc["lines"])
            for line in doc["lines"]:
                if line["role"] == "col_header":
                    continue
                upper = line["text"].upper()
                for prefix in forbidden_prefixes:
                    self.assertFalse(
                        upper.startswith(prefix),
                        f"Synthetic prefix {prefix!r} leaked into {sample['family']}: {line['text']!r}",
                    )

    def test_synthetic_regions_preserve_four_point_polygons_and_perturbation_geometry(self):
        from receipt_lab.unlabeled_gen import build_unlabeled_plan, synthetic_ocr_regions

        plan = build_unlabeled_plan(count=16, seed=7, batch_index=0)
        saw_rotated = False
        saw_curled = False
        for sample in plan:
            regions, meta = synthetic_ocr_regions(sample)
            self.assertTrue(regions)
            for reg in regions:
                self.assertEqual(len(reg["polygon"]), 4)
                self.assertTrue(0.0 <= reg["score"] <= 1.0)
                self.assertTrue(isinstance(reg["text"], str) and reg["text"].strip())
            if sample["variant"] == "perturbed":
                if abs(meta["angle_deg"]) >= 1.5:
                    saw_rotated = True
                if abs(meta["curl_amp_px"]) >= 2.0:
                    saw_curled = True
        self.assertTrue(saw_rotated)
        self.assertTrue(saw_curled)

    def test_render_and_publish_unlabeled_with_pillow_when_available(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow not installed in this Python environment")
        font_path = Path(r"C:\Windows\Fonts\consola.ttf")
        if not font_path.is_file():
            self.skipTest("Consolas font not present")

        from receipt_lab.unlabeled_gen import generate_unlabeled
        from receipt_lab.workspace import initialize, read_run

        with tempfile.TemporaryDirectory(prefix="tuki-unlabeled-test-") as scratch:
            workspace = Path(scratch) / "ws"
            initialize(workspace)
            result = generate_unlabeled(workspace, count=16, seed=42, batch_index=0, font_path=font_path)
            self.assertEqual(result["status"], "generated")
            self.assertEqual(result["images"], 16)
            self.assertEqual(result["recipe"], "ar_unlabeled_v1")
            run_dir, manifest = read_run(workspace, result["run_id"])
            self.assertEqual(manifest["metadata"]["recipe_id"], "ar_unlabeled_v1")
            self.assertTrue((run_dir / "plan.json").is_file())
            plan = json.loads((run_dir / "plan.json").read_bytes())["samples"]
            self.assertEqual(len(plan), 16)
            for sample in plan:
                png = (run_dir / "images" / f"{sample['sample_id']}.png").read_bytes()
                self.assertTrue(png.startswith(b"\x89PNG"))


class SpatialParserTier0Tests(unittest.TestCase):
    def _make_box(self, text, x0, y0, x1, y1, angle_deg=0.0, score=0.96):
        cx, cy = 360.0, 300.0
        rad = math.radians(angle_deg)
        ca, sa = math.cos(rad), math.sin(rad)

        def rot(x, y):
            dx, dy = x - cx, y - cy
            return [round(cx + dx * ca - dy * sa, 2), round(cy + dx * sa + dy * ca, 2)]

        return {
            "text": text,
            "score": score,
            "polygon": [rot(x0, y0), rot(x1, y0), rot(x1, y1), rot(x0, y1)],
        }

    def test_parses_all_eight_unlabeled_families_clean_and_perturbed_with_zero_false_accepts(self):
        from receipt_lab.spatial_parser import parse_spatial_receipt
        from receipt_lab.unlabeled_gen import build_unlabeled_plan, synthetic_ocr_regions

        plan = build_unlabeled_plan(count=32, seed=42, batch_index=0)
        accepted = 0
        for sample in plan:
            regions, _ = synthetic_ocr_regions(sample, shuffle=True)
            result = parse_spatial_receipt(regions)
            tx = sample["transaction"]

            if tx["document_kind"] == "payment_only":
                self.assertEqual(result["status"], "rejected_non_purchase", sample["sample_id"])
                self.assertEqual(result["items"], [], sample["sample_id"])
                continue

            if sample["missing_total"]:
                self.assertEqual(result["status"], "needs_review", sample["sample_id"])
                self.assertIn("missing_total", result["reasons"], sample["sample_id"])
                continue

            self.assertEqual(
                result["status"],
                "accepted",
                f"{sample['sample_id']} ({sample['family']}/{sample['variant']}) failed: {result['reasons']}",
            )
            accepted += 1
            self.assertEqual(result["totalAtomic"], tx["total_atomic"], sample["sample_id"])
            self.assertEqual(len(result["items"]), len(tx["items"]), sample["sample_id"])
            for got, exp in zip(result["items"], tx["items"]):
                self.assertEqual(got["lineTotalAtomic"], exp["line_amount_atomic"], sample["sample_id"])
                # Package-rounding line must keep exact printed 66600, never rewritten to 66667.
                if exp.get("package_rounding"):
                    self.assertEqual(got["lineTotalAtomic"], "66600")
                    self.assertEqual(got["unitPriceAtomic"], "100100")
                    self.assertEqual(got["quantity"], "0.666")
                if exp["print_qty_unit"]:
                    self.assertEqual(got["quantity"], exp["quantity_canonical"], sample["sample_id"])
                    self.assertEqual(got["unitPriceAtomic"], exp["unit_price_atomic"], sample["sample_id"])
                # Normalized description preserves product name without inline VAT tag.
                self.assertTrue(
                    exp["description"].startswith(got["description"]) or got["description"].startswith(exp["description"][:18]),
                    f"desc mismatch on {sample['sample_id']}: got={got['description']!r} exp={exp['description']!r}",
                )

            exp_deducts = [d["amount_atomic"] for d in tx["discounts"] if d["accounting"] == "deduct_from_items"]
            got_deducts = [d["amountAtomic"] for d in result["discounts"] if d["accounting"] == "deduct_from_items"]
            self.assertEqual(got_deducts, exp_deducts, sample["sample_id"])

        self.assertEqual(accepted, 28)

    def test_heavy_skew_still_pairs_descriptions_and_right_aligned_prices(self):
        from receipt_lab.spatial_parser import parse_spatial_receipt

        # +6.5 deg rotation shifts right-column x=640 vertically by ~68 px (>2 full line heights!).
        rows = [
            ("SUPERMERCADO PRUEBA S.A.", 50, 40, 420, 64, None),
            ("CUIT: 30-70912345-6", 50, 74, 340, 98, None),
            ("LECHE ENTERA 1L", 50, 120, 260, 144, ("1.500,00", 540, 120, 660, 144)),
            ("YERBA MATE 500G", 50, 156, 260, 180, ("4.200,00", 540, 156, 660, 180)),
            ("AZUCAR 1KG", 50, 192, 200, 216, ("1.100,00", 540, 192, 660, 216)),
            ("TOTAL", 50, 240, 140, 264, ("6.800,00", 540, 240, 660, 264)),
            ("EFECTIVO", 50, 276, 180, 300, ("10.000,00", 525, 276, 660, 300)),
            ("VUELTO", 50, 312, 160, 336, ("3.200,00", 540, 312, 660, 336)),
        ]
        regions = []
        for left_txt, x0, y0, x1, y1, right in rows:
            regions.append(self._make_box(left_txt, x0, y0, x1, y1, angle_deg=6.5))
            if right:
                rtxt, rx0, ry0, rx1, ry1 = right
                regions.append(self._make_box(rtxt, rx0, ry0, rx1, ry1, angle_deg=6.5))
        regions.reverse()

        result = parse_spatial_receipt(regions)
        self.assertEqual(result["status"], "accepted", result["reasons"])
        self.assertAlmostEqual(result["geometry"]["angleDeg"], 6.5, delta=0.5)
        self.assertEqual(
            [(i["description"], i["lineTotalAtomic"]) for i in result["items"]],
            [("LECHE ENTERA 1L", "150000"), ("YERBA MATE 500G", "420000"), ("AZUCAR 1KG", "110000")],
        )
        self.assertEqual(result["totalAtomic"], "680000")

    def test_safety_gates_reject_mismatch_qr_mismatch_ambiguous_money_and_low_ocr(self):
        from receipt_lab.spatial_parser import parse_spatial_receipt

        def base_regions(total_txt="5.700,00", second_price="4.200,00", price_score=0.95):
            return [
                self._make_box("COMERCIO PRUEBA", 50, 40, 320, 64),
                self._make_box("LECHE ENTERA 1L", 50, 100, 280, 124),
                self._make_box("1.500,00", 540, 100, 660, 124, score=price_score),
                self._make_box("YERBA MATE 500G", 50, 136, 280, 160),
                self._make_box(second_price, 540, 136, 660, 160),
                self._make_box("TOTAL", 50, 184, 150, 208),
                self._make_box(total_txt, 540, 184, 660, 208),
            ]

        # 1. Accounting mismatch never fabricates a discount.
        bad_total = parse_spatial_receipt(base_regions(total_txt="5.000,00"))
        self.assertEqual(bad_total["status"], "needs_review")
        self.assertIn("total_mismatch", bad_total["reasons"])
        self.assertEqual(bad_total["discounts"], [])

        # 2. QR mismatch blocks acceptance even when printed total balances.
        bad_qr = parse_spatial_receipt(base_regions(), qr_total_atomic="570001")
        self.assertEqual(bad_qr["status"], "needs_review")
        self.assertIn("qr_mismatch", bad_qr["reasons"])

        # 3. Dropped decimal delimiter ("420000") is flagged, never silently divided by 100.
        dropped_sep = parse_spatial_receipt(base_regions(second_price="420000"))
        self.assertEqual(dropped_sep["status"], "needs_review")
        self.assertTrue(
            "ambiguous_money_format" in dropped_sep["reasons"] or "total_mismatch" in dropped_sep["reasons"]
        )

        # 4. Low OCR confidence on monetary token blocks automatic acceptance.
        low_score = parse_spatial_receipt(base_regions(price_score=0.42))
        self.assertEqual(low_score["status"], "needs_review")
        self.assertIn("low_ocr_confidence", low_score["reasons"])

    def test_ambiguous_unsigned_discount_marks_unknown_and_blocks_acceptance(self):
        from receipt_lab.spatial_parser import parse_spatial_receipt

        regions = [
            self._make_box("COMERCIO PRUEBA", 50, 40, 320, 64),
            self._make_box("LECHE ENTERA 1L", 50, 100, 280, 124),
            self._make_box("1.500,00", 540, 100, 660, 124),
            # Unsigned, ambiguous discount wording ("BENEFICIO CLUB 200,00"): neither negative nor "ya incluido".
            self._make_box("PROMO CLUB", 50, 136, 220, 160),
            self._make_box("200,00", 560, 136, 660, 160),
            self._make_box("TOTAL", 50, 184, 150, 208),
            self._make_box("1.300,00", 540, 184, 660, 208),
        ]
        result = parse_spatial_receipt(regions)
        self.assertEqual(result["status"], "needs_review")
        self.assertTrue(any(d["accounting"] == "unknown" for d in result["discounts"]))
        self.assertIn("unknown_discount_accounting", result["reasons"])

    def test_real_world_argentine_traps_off_brand_pack_volume_ean_and_post_total_text(self):
        from receipt_lab.spatial_parser import parse_spatial_receipt

        # Synthetic reproduction of real Argentine supermarket POS idioms:
        # - Pack volume "1.75 LTS" inside description (must NOT become right_money = 175!)
        # - Brand name "OFF!" with inline (21,00) VAT tag (must NOT trigger discount keyword!)
        # - Multiplier + EAN barcode line "1×12.990,00/7790001234567   12.990,00"
        # - Unlabeled text lines immediately after TOTAL at mid-page height (v_rel ~0.55)
        regions = [
            self._make_box("SUPERMERCADO MODELO S.A.", 30, 30, 380, 54),
            self._make_box("CUIT: 30-70912345-6", 30, 64, 300, 88),
            self._make_box("BEBIDA COLA BOTELLA 1.75 LTS (21,00)", 30, 110, 520, 134),
            self._make_box("1×3.100,00/7790001111111", 30, 146, 360, 170),
            self._make_box("3.100,00", 560, 146, 680, 170),
            self._make_box("OFF! AEROSOL VERDE 170ML (21,00)", 30, 182, 490, 206),
            self._make_box("1x12.990,00/7790002222222", 30, 218, 370, 242),
            self._make_box("12.990,00", 550, 218, 680, 242),
            self._make_box("SUBTOTAL", 30, 260, 160, 284),
            self._make_box("16.090,00", 550, 260, 680, 284),
            self._make_box("TOTAL", 30, 296, 130, 320),
            self._make_box("16.090,00", 550, 296, 680, 320),
            # Mid-page post-total unlabeled text lines (e.g., tender section title / card ref / footer).
            self._make_box("MEDIOS/PAGO", 30, 332, 180, 356),
            self._make_box("DEBITO VISA", 30, 368, 200, 392),
            self._make_box("16.090,00", 550, 368, 680, 392),
            self._make_box("AUTORIZACION 987654", 30, 404, 280, 428),
            self._make_box("DATO ADICIONAL COMERCIO", 30, 440, 320, 464),
            self._make_box("OTRA LINEA INFORMATIVA", 30, 476, 320, 500),
            self._make_box("CONSERVE SU TICKET", 30, 512, 300, 536),
        ]
        result = parse_spatial_receipt(regions)
        self.assertEqual(result["status"], "accepted", result["reasons"])
        self.assertEqual(result["totalAtomic"], "1609000")
        self.assertEqual(len(result["items"]), 2)
        self.assertEqual(
            [(i["description"], i["quantity"], i["unitPriceAtomic"], i["lineTotalAtomic"]) for i in result["items"]],
            [
                ("BEBIDA COLA BOTELLA 1.75 LTS", "1", "310000", "310000"),
                ("OFF! AEROSOL VERDE 170ML", "1", "1299000", "1299000"),
            ],
        )

    def test_unpriced_subtitle_between_item_and_discount_and_comma_thousands_money(self):
        from receipt_lab.spatial_parser import parse_spatial_receipt

        regions = [
            self._make_box("TIENDA EJEMPLO S.A.", 30, 30, 320, 54),
            self._make_box("ZAPATILLAS RUNNING T42", 30, 90, 380, 114),
            self._make_box("100,000.00", 530, 90, 680, 114),
            # Unpriced brand/SKU subtitle immediately after a priced item.
            self._make_box("LINEA DEPORTIVA", 30, 126, 240, 150),
            self._make_box("50% PROMO LIQUIDACION", 30, 162, 340, 186),
            self._make_box("-50,000.00", 530, 162, 680, 186),
            self._make_box("TOTAL", 30, 210, 140, 234),
            self._make_box("50,000.00", 545, 210, 680, 234),
        ]
        result = parse_spatial_receipt(regions)
        self.assertEqual(result["status"], "accepted", result["reasons"])
        self.assertEqual(result["totalAtomic"], "5000000")
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["lineTotalAtomic"], "10000000")
        self.assertEqual(len(result["discounts"]), 1)
        self.assertEqual(result["discounts"][0]["accounting"], "deduct_from_items")
        self.assertEqual(result["discounts"][0]["amountAtomic"], "5000000")


class SpatialEvalTests(unittest.TestCase):
    def test_score_prediction_detects_false_accept_monetary_error_and_correct_abstention(self):
        from receipt_lab.spatial_eval import aggregate_scores, score_prediction
        from receipt_lab.spatial_parser import parse_spatial_receipt
        from receipt_lab.unlabeled_gen import build_unlabeled_plan, synthetic_ocr_regions

        plan = build_unlabeled_plan(count=16, seed=42, batch_index=0)
        rows = []
        for sample in plan:
            regions, _ = synthetic_ocr_regions(sample, shuffle=True)
            pred = parse_spatial_receipt(regions)
            rows.append(score_prediction(pred, sample, parser_ms=0.5, ocr_s=0.0))

        agg = aggregate_scores(rows)
        self.assertEqual(agg["total_samples"], 16)
        self.assertEqual(agg["false_accepted_monetary_errors"], 0)
        self.assertEqual(agg["accepted_count"], agg["expected_accept"])

        # Synthetic corrupted accepted prediction MUST be flagged as a false_accepted_monetary_error.
        purchase = next(s for s in plan if s["expect_accept"])
        fake_bad = {
            "status": "accepted",
            "documentKind": "purchase",
            "totalAtomic": "99999999",
            "items": [{"description": "WRONG", "quantity": None, "unitPriceAtomic": None, "lineTotalAtomic": "99999999"}],
            "discounts": [],
            "reasons": [],
        }
        bad_score = score_prediction(fake_bad, purchase)
        self.assertTrue(bad_score["false_accepted_monetary_error"])
        self.assertEqual(bad_score["outcome_category"], "false_accept_monetary")

    def test_run_warm_paddle_eval_with_injected_runner_rejects_git_output_and_writes_summary(self):
        from receipt_lab.spatial_eval import run_warm_paddle_eval
        from receipt_lab.unlabeled_gen import build_unlabeled_plan, synthetic_ocr_regions
        from receipt_lab.workspace import LabError, encoded, initialize, publish_run

        plan = build_unlabeled_plan(count=16, seed=99, batch_index=0)
        by_id = {s["sample_id"]: s for s in plan}

        with tempfile.TemporaryDirectory(prefix="tuki-spatial-eval-test-") as scratch:
            ws = Path(scratch) / "ws"
            initialize(ws)
            files = {"plan.json": encoded({"config": {"recipe_id": "ar_unlabeled_v1"}, "samples": plan})}
            for s in plan:
                # 1x1 tiny placeholder PNG bytes for injected-runner unit test.
                files[f"images/{s['sample_id']}.png"] = b"\x89PNG\r\n\x1a\n"
            run_dir = publish_run(ws, "unlabeled-test001", files, metadata={"recipe_id": "ar_unlabeled_v1"})

            # Git destination must fail closed before writes.
            with self.assertRaises(LabError):
                run_warm_paddle_eval(
                    run_dir,
                    output_dir=ROOT / "should-never-write",
                    ocr_runner=lambda image_path: synthetic_ocr_regions(by_id[image_path.stem])[0],
                )

            out_dir = Path(scratch) / "eval-out"
            summary = run_warm_paddle_eval(
                run_dir,
                output_dir=out_dir,
                ocr_runner=lambda image_path: synthetic_ocr_regions(by_id[image_path.stem])[0],
            )
            self.assertEqual(summary["total_samples"], 16)
            self.assertEqual(summary["false_accepted_monetary_errors"], 0)
            self.assertTrue((out_dir / "summary.json").is_file())
            self.assertTrue((out_dir / "details.json").is_file())

    def test_long_40_item_receipt_parses_cleanly_with_tier0(self):
        from receipt_lab.spatial_parser import parse_spatial_receipt
        from receipt_lab.unlabeled_gen import build_long_receipt_sample, synthetic_ocr_regions

        sample = build_long_receipt_sample(item_count=40, seed=42)
        self.assertEqual(len(sample["transaction"]["items"]), 40)
        regions, _ = synthetic_ocr_regions(sample, shuffle=True)
        pred = parse_spatial_receipt(regions)
        self.assertEqual(pred["status"], "accepted", pred["reasons"])
        self.assertEqual(len(pred["items"]), 40)
        self.assertEqual(pred["totalAtomic"], sample["transaction"]["total_atomic"])

    def test_rapidocr_regions_from_and_soak_metrics(self):
        from types import SimpleNamespace
        from receipt_lab.spatial_eval import rapidocr_regions_from, run_ocr_soak

        empty = SimpleNamespace(boxes=None, txts=None, scores=None)
        self.assertEqual(rapidocr_regions_from(empty), [])

        mock_out = SimpleNamespace(
            boxes=[[[10.0, 20.0], [120.0, 20.0], [120.0, 44.0], [10.0, 44.0]]],
            txts=("TOTAL 1.500,00",),
            scores=(0.98,),
        )
        regions = rapidocr_regions_from(mock_out)
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0]["text"], "TOTAL 1.500,00")
        self.assertAlmostEqual(regions[0]["score"], 0.98)
        self.assertEqual(len(regions[0]["polygon"]), 4)

        rss_vals = iter([100_000_000, 102_000_000, 103_000_000, 103_000_000, 103_000_000, 103_000_000])
        soak = run_ocr_soak(
            [Path("a.png"), Path("b.png")],
            ocr_runner=lambda _p: regions,
            rss_fn=lambda: next(rss_vals, 103_000_000),
            iterations=4,
        )
        self.assertEqual(soak["iterations"], 4)
        self.assertEqual(soak["rss_after_warmup_bytes"], 102_000_000)
        self.assertEqual(soak["rss_final_bytes"], 103_000_000)
        self.assertEqual(soak["rss_delta_bytes"], 1_000_000)


if __name__ == "__main__":
    unittest.main()
