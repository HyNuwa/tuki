"""Deterministic preflight controls; no download or model execution."""
import io
import subprocess
import tempfile
from contextlib import redirect_stderr
from unittest.mock import patch
import sys
import unittest
from pathlib import Path

import compare_2b
import literal


class ComparisonTests(unittest.TestCase):
    def test_acquisition_rejects_experiment_options_without_side_effects(self):
        with tempfile.TemporaryDirectory(prefix="tuki-qwen-options-") as temp:
            root = Path(temp)
            marker = root / "existing.txt"
            marker.write_bytes(b"preserve")
            output = root / "requested-output"
            for extra in (["--output", str(output)], ["--split", "development"],
                          ["--split", "heldout"], ["--freeze", str(root / "freeze.json")]):
                with self.subTest(extra=extra), patch.object(sys, "argv", ["compare_2b.py",
                        "--root", str(root), "--acquire", *extra]), \
                        patch.object(compare_2b, "acquire") as acquire, \
                        patch.object(literal, "run") as infer, redirect_stderr(io.StringIO()) as errors:
                    with self.assertRaises(SystemExit) as raised:
                        compare_2b.main()
                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn("--acquire cannot be combined with --output, --split or --freeze", errors.getvalue())
                    acquire.assert_not_called()
                    infer.assert_not_called()
                    self.assertEqual(marker.read_bytes(), b"preserve")
                    self.assertEqual(list(root.iterdir()), [marker])
                    self.assertFalse(output.exists())

    def test_acquisition_without_experiment_options_still_runs(self):
        with tempfile.TemporaryDirectory(prefix="tuki-qwen-acquire-") as temp:
            root = Path(temp) / "artifacts"
            with patch.object(sys, "argv", ["compare_2b.py", "--root", str(root), "--acquire"]), \
                    patch.object(compare_2b, "acquire") as acquire:
                self.assertEqual(compare_2b.main(), 0)
                acquire.assert_called_once_with(root)
                self.assertFalse(root.exists())

    def test_non_acquisition_split_defaults_and_explicit_values_are_preserved(self):
        with tempfile.TemporaryDirectory(prefix="tuki-qwen-split-") as temp:
            for extra, expected in (([], "development"), (["--split", "development"], "development"),
                                    (["--split", "heldout"], "heldout")):
                with self.subTest(extra=extra), patch.object(sys, "argv", ["compare_2b.py",
                        "--root", temp, "--output", str(Path(temp) / "output"), "--freeze-only", *extra]), \
                        patch.object(literal, "MODEL_HASH"), patch.object(literal, "source_hashes"), \
                        patch.object(literal, "run", return_value=7) as run:
                    self.assertEqual(compare_2b.main(), 7)
                    self.assertEqual(run.call_args.args[0].split, expected)
                    self.assertTrue(run.call_args.args[0].freeze_only)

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
