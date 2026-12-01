import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal

from tests.test_cli import ROOT, invoke, snapshot


class Generation(unittest.TestCase):
    def test_financial_truth_keeps_zero_missing_prints_weights_and_net_promotions(self):
        from receipt_lab.generate import build_plan
        rows = build_plan(100,42)
        zero = rows[0]["transaction"]["items"][0]
        self.assertEqual(zero["line_amount"],"0.00")
        self.assertFalse(zero["print_quantity"])
        self.assertFalse(zero["print_unit_price"])
        weighted = next(r for r in rows if r["family"]=="weighted")["transaction"]["items"][0]
        self.assertEqual((weighted["quantity"],weighted["purchase_unit"]),("0.750","kg"))
        promo = next(r for r in rows if r["family"]=="promotions")["transaction"]
        first = promo["items"][0]
        self.assertEqual(Decimal(first["gross_unit_price"])-Decimal(first["unit_price"]),Decimal("200"))
        self.assertEqual(sum(Decimal(i["line_amount"]) for i in promo["items"])-Decimal(promo["total"]),Decimal("50"))
        self.assertEqual(promo["general_discount"],"50.00")
        self.assertTrue(any(r["transaction"]["document_kind"]=="payment_only" for r in rows))

    def test_resource_limit_and_path_rejections_preserve_prior_runs(self):
        from receipt_lab.generate import build_plan
        from receipt_lab.workspace import LabError, initialize, publish_run
        with tempfile.TemporaryDirectory(prefix="receipt-lab-reject-") as scratch:
            workspace = Path(scratch)/"workspace"
            initialize(workspace)
            before = snapshot(workspace)
            with self.assertRaises(LabError) as error: build_plan(102,42)
            self.assertEqual(error.exception.exit_code,5)
            with self.assertRaises(LabError): publish_run(workspace,"bad-run",{"../escape":b"x"})
            self.assertEqual(before,snapshot(workspace))

    def test_cli_generation_has_reproducible_pngs_traces_and_no_overwrite(self):
        python = os.environ.get("RECEIPT_LAB_RENDER_PYTHON")
        font = os.environ.get("RECEIPT_LAB_TEST_FONT")
        if not python or not font:
            self.skipTest("Explicit local Pillow runtime/font integration not configured")
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            reports, payload_hashes = [], []
            for name in ("first", "second"):
                workspace = Path(scratch) / name
                self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
                args = [python, "-B", str(ROOT / "cli.py"), "generate", "--workspace", str(workspace),
                        "--recipe", "ar_core", "--count", "20", "--seed", "42", "--font", font]
                result = subprocess.run(args, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                directory = workspace / "runs" / report["run_id"]
                pngs = list((directory / "images").glob("*.png"))
                self.assertEqual(len(pngs), 20)
                self.assertTrue(all(p.read_bytes().startswith(b"\x89PNG") for p in pngs))
                self.assertEqual(len(list((directory / "traces").glob("*.json"))), 20)
                before = snapshot(workspace)
                repeated = subprocess.run(args, capture_output=True, text=True)
                self.assertEqual(repeated.returncode, 3)
                self.assertEqual(snapshot(workspace), before)
                reports.append(report)
                payload_hashes.append(snapshot(directory))
            self.assertEqual(reports[0], reports[1])
            self.assertEqual(payload_hashes[0], payload_hashes[1])

    def test_run_publication_is_immutable_and_integrity_checked(self):
        from receipt_lab.workspace import LabError, initialize, publish_run, read_run
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            workspace = Path(scratch) / "workspace"
            initialize(workspace)
            publish_run(workspace, "fixture-run", {"folder/example.txt": b"fictional"})
            directory, manifest = read_run(workspace, "fixture-run")
            self.assertEqual((directory / "folder/example.txt").read_bytes(), b"fictional")
            self.assertEqual(manifest["run_id"], "fixture-run")
            before = snapshot(workspace)
            with self.assertRaises(LabError):
                publish_run(workspace, "fixture-run", {"folder/example.txt": b"changed"})
            self.assertEqual(snapshot(workspace), before)
            self.assertEqual(invoke("sources", "audit", "--workspace", workspace,
                                    "--registry", ROOT / "sources.yaml").returncode, 0)
            (directory / "folder/example.txt").write_bytes(b"tampered")
            before = snapshot(workspace)
            with self.assertRaises(LabError):
                read_run(workspace, "fixture-run")
            self.assertEqual(snapshot(workspace), before)

    def test_transactions_and_group_plan_are_deterministic_before_rendering(self):
        from receipt_lab.generate import build_plan
        first = build_plan(100, 42)
        self.assertEqual(first, build_plan(100, 42))
        self.assertNotEqual(first, build_plan(100, 43))
        self.assertEqual(len(first), 100)
        self.assertEqual(len({row["group_id"] for row in first}), 50)
        families, groups = {}, {}
        for row in first:
            families.setdefault(row["family"], set()).add(row["split"])
            groups.setdefault(row["group_id"], set()).add(row["split"])
        self.assertEqual(len(families), 8)
        self.assertTrue(all(len(values) == 1 for values in [*families.values(), *groups.values()]))
        self.assertEqual({split: sum(r["split"] == split for r in first) for split in ("train", "dev", "test")},
                         {"train": 80, "dev": 10, "test": 10})


if __name__ == "__main__":
    unittest.main()
