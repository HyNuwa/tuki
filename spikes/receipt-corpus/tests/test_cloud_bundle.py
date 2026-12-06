import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.test_cli import ROOT, invoke, snapshot


def portable_fixture(root):
    from cloud.contract import LiteralReceipt
    from cloud.validate_data import PROMPT
    from receipt_lab.workspace import encoded
    root.mkdir()
    schema = LiteralReceipt.model_json_schema()
    target = {"items": [{"descripcion": "LCHE 1L", "cantidad_raw": None, "precio_unitario_raw": None,
                          "importe_raw": "0,00", "line_ids": ["p", "a"]}], "total_raw": None, "descuentos_raw": None}
    observed = {"ocr_lines": [{"line_id": "p", "text": "LCHE 1L"}, {"line_id": "a", "text": "0,00"}]}
    row = {"messages": [{"role": "system", "content": PROMPT + json.dumps(schema, sort_keys=True, ensure_ascii=True)},
                        {"role": "user", "content": json.dumps(observed)},
                        {"role": "assistant", "content": json.dumps(target)}]}
    evidence = []
    for name, role in (("descripcion", "product"), ("cantidad_raw", "purchase_quantity"),
                       ("precio_unitario_raw", "unit_price"), ("importe_raw", "item_amount")):
        supported = name in {"descripcion", "importe_raw"}
        evidence.append({"pointer": "/items/0/" + name, "role": role,
                         "line_id": ("p" if name == "descripcion" else "a") if supported else None,
                         "span": [0, 7 if name == "descripcion" else 4] if supported else None,
                         "alignment": "supported" if supported else "abstained",
                         "abstention_reason": None if supported else "missing"})
    for name, role in (("total_raw", "total"), ("descuentos_raw", "general_discount")):
        evidence.append({"pointer": "/" + name, "role": role, "line_id": None, "span": None,
                         "alignment": "abstained", "abstention_reason": "missing"})
    row_bytes = (json.dumps(row, sort_keys=True, ensure_ascii=True) + "\n").encode()
    members = {}
    for index, split in enumerate(("train", "dev", "test")):
        (root / (split + ".jsonl")).write_bytes(row_bytes)
        members[split] = [{"example_id": hashlib.sha256(split.encode()).hexdigest(), "group_id": "group-" + split,
                          "template_family": ("compact", "qty-first", "columns")[index],
                          "image_sha256": hashlib.sha256((split + "image").encode()).hexdigest(),
                          "source_kind": "synthetic", "split": split, "row_index": 0,
                          "row_sha256": hashlib.sha256(row_bytes).hexdigest(), "evidence": evidence,
                          "source_export_sha256": "a" * 64, "recipe_id": "ar_diverse_v1"}]
    coverage = {"counts": {"train": 1, "dev": 1, "test": 1}, "items": 3, "exclusions": {},
                "recipes": {"ar_diverse_v1": 3}, "synthetic_only": True, "real_world_quality_claim": False}
    for name, value in (("schema.json", schema), ("membership.json", members), ("coverage.json", coverage)):
        (root / name).write_bytes(encoded(value))
    (root / "prompt.txt").write_bytes(PROMPT.encode())
    for name in ("contract.py", "validate_data.py"):
        (root / name).write_bytes((ROOT / "cloud" / name).read_bytes())
    manifest = {"schema_version": "receipt-cloud-data.v1", "simulation_only": True, "training_run": False,
                "counts": {"train": 1, "dev": 1, "test": 1},
                "model": {"id": "Qwen/Qwen3.5-0.8B", "revision": "2fc06364715b967f1860aea9cf38778875588b17"},
                "source_exports": [{"manifest_sha256": "a" * 64, "evidence_chain_sha256": "b" * 64,
                    "generation_sha256": "c" * 64, "recipe_id": "ar_diverse_v1", "source_kind": "synthetic",
                    "counts": {"train": 1, "dev": 1, "test": 1},
                    "code": {k: "d" * 64 for k in ("generator_sha256", "renderer_sha256", "recipe_sha256")}}]}
    refresh_manifest(root, manifest)
    return manifest


def refresh_manifest(root, manifest):
    manifest["files"] = {p.name: {"bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                         for p in root.iterdir() if p.is_file() and p.name != "manifest.json"}
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class CloudBundle(unittest.TestCase):
    def test_private_metadata_and_item_line_association_are_not_portable(self):
        from cloud.validate_data import validate_data
        for mode in ("extra_evidence", "null_origin", "coverage", "item_lines"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix="cloud-projection-") as scratch:
                root = Path(scratch) / "data"
                manifest = portable_fixture(root)
                membership = json.loads((root / "membership.json").read_bytes())
                if mode == "extra_evidence":
                    membership["train"][0]["evidence"][0]["private_origin"] = "SYNTHETIC_PRIVATE_PATH"
                elif mode == "null_origin":
                    membership["train"][0]["evidence"][1]["line_id"] = "SYNTHETIC_PRIVATE_PATH"
                    membership["train"][0]["evidence"][1]["span"] = [0, 1]
                elif mode == "coverage":
                    coverage = json.loads((root / "coverage.json").read_bytes())
                    coverage["private_origin"] = "SYNTHETIC_PRIVATE_PATH"
                    (root / "coverage.json").write_text(json.dumps(coverage), encoding="utf-8")
                else:
                    path = root / "train.jsonl"
                    row = json.loads(path.read_bytes())
                    target = json.loads(row["messages"][-1]["content"])
                    target["items"][0]["line_ids"] = ["p"]
                    row["messages"][-1]["content"] = json.dumps(target)
                    raw = (json.dumps(row, sort_keys=True, ensure_ascii=True) + "\n").encode()
                    path.write_bytes(raw)
                    membership["train"][0]["row_sha256"] = hashlib.sha256(raw).hexdigest()
                (root / "membership.json").write_text(json.dumps(membership), encoding="utf-8")
                refresh_manifest(root, manifest)
                before = snapshot(root)
                with self.assertRaises(ValueError):
                    validate_data(root)
                self.assertEqual(snapshot(root), before)

    def test_plain_validator_invocation_does_not_create_bytecode_in_data(self):
        with tempfile.TemporaryDirectory(prefix="cloud-plain-python-") as scratch:
            root = Path(scratch) / "data"
            portable_fixture(root)
            before = snapshot(root)
            env = {k: v for k, v in os.environ.items() if k not in {"PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"}}
            result = subprocess.run([sys.executable, str(root / "validate_data.py"), "--data", str(root)],
                                    env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((root / "__pycache__").exists())
            self.assertEqual(snapshot(root), before)

    def test_postwrite_validation_failure_keeps_attempt_incomplete(self):
        from receipt_lab.cloud_bundle import create_package
        from cloud.validate_data import validate_data
        with tempfile.TemporaryDirectory(prefix="cloud-interrupted-") as scratch:
            data, output = Path(scratch) / "data", Path(scratch) / "output"
            portable_fixture(data)
            count = 0
            def validate(path, **kwargs):
                nonlocal count
                count += 1
                if count == 2:
                    raise ValueError("synthetic_postwrite_failure")
                return validate_data(path, **kwargs)
            with patch("cloud.validate_data.validate_data", side_effect=validate):
                with self.assertRaises(ValueError):
                    create_package(data, output)
            self.assertTrue((output / ".incomplete").is_file())

    def test_training_package_never_nests_output_inside_immutable_input(self):
        from receipt_lab.cloud_bundle import create_package
        from receipt_lab.workspace import LabError
        with tempfile.TemporaryDirectory(prefix="cloud-package-") as scratch:
            root = Path(scratch) / "data"
            portable_fixture(root)
            before = snapshot(root)
            with self.assertRaises(LabError):
                create_package(root, root / "must-not-create")
            self.assertEqual(snapshot(root), before)
            package = Path(scratch) / "package"
            result = create_package(root, package)
            self.assertEqual(result["counts"], {"train": 1, "dev": 1, "test": 1})
            self.assertEqual(snapshot(root), before)
            self.assertTrue((package / "train_adapter.py").is_file())
            self.assertFalse(any(p.suffix in {".png", ".safetensors", ".whl"} for p in package.rglob("*")))

    def test_standalone_validator_rejects_private_origin_even_with_consistent_hashes(self):
        from cloud.validate_data import validate_data
        with tempfile.TemporaryDirectory(prefix="cloud-origin-") as scratch:
            root = Path(scratch) / "data"
            manifest = portable_fixture(root)
            self.assertEqual(validate_data(root)[0]["counts"], {"train": 1, "dev": 1, "test": 1})
            manifest["source_exports"][0]["source_kind"] = "private"
            refresh_manifest(root, manifest)
            before = snapshot(root)
            with self.assertRaises(ValueError):
                validate_data(root)
            self.assertEqual(snapshot(root), before)

    def test_standalone_rejects_global_leakage_numeric_roles_and_extra_files(self):
        from cloud.validate_data import validate_data
        for change in ("group", "role", "extra"):
            with self.subTest(change=change), tempfile.TemporaryDirectory(prefix="cloud-invariants-") as scratch:
                root = Path(scratch) / "data"
                manifest = portable_fixture(root)
                if change == "extra":
                    (root / ".env").write_text("SYNTHETIC_SECRET_MARKER")
                else:
                    membership = json.loads((root / "membership.json").read_bytes())
                    if change == "group":
                        membership["dev"][0]["group_id"] = membership["train"][0]["group_id"]
                    else:
                        membership["train"][0]["evidence"][3]["role"] = "unit_price"
                    (root / "membership.json").write_text(json.dumps(membership), encoding="utf-8")
                    refresh_manifest(root, manifest)
                before = snapshot(root)
                with self.assertRaises(ValueError):
                    validate_data(root)
                self.assertEqual(snapshot(root), before)

    def test_portable_cli_exports_only_validated_synthetic_rows_and_rejects_tampering(self):
        source = os.environ.get("RECEIPT_LAB_TEST_EXPORT")
        if not source:
            self.skipTest("Explicit existing synthetic OCR export integration not configured")
        with tempfile.TemporaryDirectory(prefix="receipt-cloud-data-") as scratch:
            output = Path(scratch) / "data"
            before = snapshot(Path(source))
            result = invoke("cloud-data", "--exports", source, "--output", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["counts"], {"train": 66, "dev": 8, "test": 10})
            self.assertEqual(snapshot(Path(source)), before)
            manifest = json.loads((output / "manifest.json").read_bytes())
            self.assertNotIn("workspace", manifest)
            self.assertNotIn(str(Path(source)), (output / "manifest.json").read_text())
            self.assertEqual(manifest["simulation_only"], True)
            check = subprocess.run([sys.executable, "-B", str(output / "validate_data.py"),
                                    "--data", str(output)], capture_output=True, text=True, timeout=30)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(json.loads(check.stdout)["examples"], 84)
            frozen = snapshot(output)
            self.assertEqual(invoke("cloud-data", "--exports", source, "--output", output).returncode, 3)
            self.assertEqual(snapshot(output), frozen)
            (output / "train.jsonl").write_bytes((output / "train.jsonl").read_bytes() + b"\n")
            changed = snapshot(output)
            bad = subprocess.run([sys.executable, "-B", str(output / "validate_data.py"), "--data", str(output)],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(bad.returncode, 4)
            self.assertEqual(snapshot(output), changed)

    def test_duplicate_exports_and_git_output_fail_before_writes(self):
        source = os.environ.get("RECEIPT_LAB_TEST_EXPORT")
        if not source:
            self.skipTest("Explicit existing synthetic OCR export integration not configured")
        with tempfile.TemporaryDirectory(prefix="receipt-cloud-reject-") as scratch:
            output = Path(scratch) / "must-not-create"
            result = invoke("cloud-data", "--exports", source, source, "--output", output)
            self.assertEqual(result.returncode, 4)
            self.assertFalse(output.exists())
            git_output = ROOT / "must-not-create-cloud-data"
            result = invoke("cloud-data", "--exports", source, "--output", git_output)
            self.assertEqual(result.returncode, 3)
            self.assertFalse(git_output.exists())


if __name__ == "__main__":
    unittest.main()
