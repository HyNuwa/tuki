"""Deterministic preflight controls; no download or model execution."""
import subprocess
import sys
import unittest
from pathlib import Path

import compare_2b
import literal


class ComparisonTests(unittest.TestCase):
    def test_low_memory_refuses_before_inference(self):
        with self.assertRaisesRegex(RuntimeError, "model_not_started"):
            compare_2b.require_host_headroom(1024**3)

    def test_host_safety_threshold_is_not_a_model_memory_claim(self):
        compare_2b.require_host_headroom(compare_2b.MIN_HOST_AVAILABLE)

    def test_import_does_not_change_existing_literal_model(self):
        self.assertEqual(literal.MODEL_HASH, "889ea3b9143cdc32146c7d530ce5f3d452ec18069086f6f4167ce9ae72a9691f")

    def test_comparison_keeps_original_freeze_inputs(self):
        original = literal.source_hashes()
        combined = compare_2b.comparison_hashes()
        for name, value in original.items():
            self.assertEqual(combined[name], value)
        self.assertEqual(combined["model_2b_sha256"], compare_2b.MODEL_SHA256)

    def test_conflicting_modes_are_rejected_before_acquisition(self):
        script = Path(compare_2b.__file__)
        result = subprocess.run([sys.executable, "-B", str(script), "--root", str(script.parent),
                                 "--acquire", "--freeze-only"], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not allowed with argument", result.stderr)


if __name__ == "__main__":
    unittest.main()
