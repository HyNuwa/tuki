import json
import os
from decimal import Decimal
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_cli import ROOT, invoke, snapshot


class DiverseGeneration(unittest.TestCase):
    def test_versioned_plan_is_deterministic_diverse_and_globally_partitioned(self):
        from receipt_lab.generate_diverse import build_plan

        rows = build_plan(100, 42, 0)
        other = build_plan(100, 42, 1)
        self.assertEqual(rows, build_plan(100, 42, 0))
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({r["group_id"] for r in rows}), 50)
        self.assertFalse({r["group_id"] for r in rows} & {r["group_id"] for r in other})
        descriptions = {i["description"] for r in rows + other for i in r["transaction"]["items"]}
        self.assertGreaterEqual(len(descriptions), 30)
        self.assertIn("LCHE ENT 1L", descriptions)
        self.assertGreaterEqual(len({len(r["transaction"]["items"]) for r in rows}), 4)
        owners = {}
        for row in rows + other:
            owners.setdefault(row["family"], set()).add(row["split"])
        self.assertTrue(all(len(splits) == 1 for splits in owners.values()))
        self.assertEqual(owners["qty-first"], {"dev"})
        self.assertEqual(owners["columns"], {"test"})

    def test_new_cli_checks_batch_bounds_without_changing_old_command_errors(self):
        with tempfile.TemporaryDirectory(prefix="receipt-diverse-cli-") as scratch:
            workspace = Path(scratch) / "workspace"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            before = snapshot(workspace)
            result = invoke("generate-diverse", "--workspace", workspace, "--count", "100",
                            "--batch-index", "12", "--font", "MUST-NOT-OPEN")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stderr), {"error": "invalid_diverse_generation_arguments"})
            old = invoke("generate", "--workspace", workspace, "--recipe", "ar_core",
                         "--count", "102", "--font", "MUST-NOT-OPEN")
            self.assertEqual(old.returncode, 5)
            self.assertEqual(json.loads(old.stderr), {"error": "scale_up_not_validated"})
            sibling = invoke("generate", "--workspace", workspace, "--recipe", "ar_core",
                             "--batch-index", "0", "--font", "MUST-NOT-OPEN")
            self.assertEqual(sibling.returncode, 2)
            self.assertEqual(json.loads(sibling.stderr), {"error": "invalid_arguments"})
            self.assertEqual(snapshot(workspace), before)

    def test_declared_weighted_vocabulary_is_used_without_changing_financial_roles(self):
        from receipt_lab.generate_diverse import build_plan, RECIPE

        rows = [r for batch in range(12) for r in build_plan(100, 42, batch)]
        weighted = {i["description"] for r in rows for i in r["transaction"]["items"] if i["purchase_unit"] == "kg"}
        self.assertEqual(weighted, set(json.loads(RECIPE.read_bytes())["weighted_products"]))
        zero = rows[0]["transaction"]["items"][0]
        self.assertEqual(zero["line_amount"], "0.00")
        self.assertFalse(zero["print_quantity"])
        self.assertFalse(zero["print_unit_price"])
        promo = next(r["transaction"] for r in rows if r["family"] == "promotions")
        first = promo["items"][0]
        self.assertEqual(Decimal(first["gross_unit_price"]) - Decimal(first["unit_price"]), Decimal("200"))
        self.assertEqual(sum(Decimal(i["line_amount"]) for i in promo["items"]) - Decimal(promo["total"]), Decimal("50"))

    def test_opt_in_cli_renders_bounded_immutable_reproducible_runs(self):
        python, font = os.environ.get("RECEIPT_LAB_RENDER_PYTHON"), os.environ.get("RECEIPT_LAB_TEST_FONT")
        if not python or not font:
            self.skipTest("Explicit local Pillow runtime/font integration not configured")
        with tempfile.TemporaryDirectory(prefix="receipt-diverse-render-") as scratch:
            payloads = []
            for name in ("first", "second"):
                workspace = Path(scratch) / name
                self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
                command = [python, "-B", str(ROOT / "cli.py"), "generate-diverse", "--workspace", str(workspace),
                           "--count", "20", "--batch-index", "0", "--seed", "42", "--font", font]
                result = subprocess.run(command, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual((report["images"], report["groups"], report["recipe"]), (20, 10, "ar_diverse_v1"))
                directory = workspace / "runs" / report["run_id"]
                self.assertEqual(len(list((directory / "images").glob("*.png"))), 20)
                before = snapshot(workspace)
                self.assertEqual(subprocess.run(command, capture_output=True, timeout=60).returncode, 3)
                self.assertEqual(snapshot(workspace), before)
                payloads.append(snapshot(directory))
            self.assertEqual(payloads[0], payloads[1])


if __name__ == "__main__":
    unittest.main()
