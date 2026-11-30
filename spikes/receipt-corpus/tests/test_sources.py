import copy
import json
from pathlib import Path
import tempfile
import unittest

from tests.test_cli import CLI, ROOT, invoke, snapshot


class SourcesCLI(unittest.TestCase):
    def test_ten_fictional_mappings_per_adapter_have_auditable_coverage(self):
        cord = json.loads((ROOT / "tests/fixtures/cord-annotations.json").read_bytes())
        original = json.loads(cord["records"][0]["ground_truth"])["valid_line"]
        variants = [copy.deepcopy(original) for _ in range(10)]
        variants[1].append({"category": "menu.cnt", "group_id": 1, "words": [{"text": "1"}]})
        variants[2].append({"category": "total.total_price", "words": [{"text": "12.00"}]})
        variants[3][0]["words"][0]["text"] = ""
        variants[4].append(copy.deepcopy(original[1]))
        variants[5].append({"category": "menu.discountprice", "group_id": 1, "words": [{"text": "2.00"}]})
        del variants[6][0]["group_id"]
        variants[7] = []
        variants[8][0]["words"][0]["text"] = None
        variants[9].append({"category": "subtotal.discount_price", "words": [{"text": "2.00"}]})
        cord["records"] = [{"ground_truth": json.dumps({"valid_line": lines})} for lines in variants]
        synthetic = json.loads((ROOT / "tests/fixtures/synthetic-annotations.json").read_bytes())
        rows = [copy.deepcopy(synthetic["records"][0]) for _ in range(10)]
        for index, row in enumerate(rows):
            fields = json.loads(row["fields"])
            if index == 1:
                fields["lines"][0]["qty"] = 0
            elif index == 2:
                fields["lines"][0]["qty"] = None
            elif index == 3:
                fields["total"] = None
            elif index == 4:
                fields["lines"] = []
            elif index == 5:
                row["split_policy"] = "train"
            elif index == 6:
                fields["lines"][0]["discount"] = 1
            elif index == 8:
                fields["lines"] = ["invalid item"]
            elif index == 9:
                fields["lines"][0]["qty"] = 2
            row["fields"] = "invalid JSON" if index == 7 else json.dumps(fields)
        synthetic["records"] = rows
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base, workspace = Path(scratch), Path(scratch) / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            for bundle, invalid, observed, unannotated in ((cord, 1, 17, 36), (synthetic, 2, 0, 44)):
                path = base / "fixture-bundle.json"
                path.write_text(json.dumps(bundle), encoding="utf-8")
                before = snapshot(base)
                result = invoke("sources", "inspect", "--workspace", workspace, "--source", bundle["source_id"], "--input", path)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["inspected_records"], 10)
                self.assertEqual(report["supported_structure_records"], 5)
                self.assertEqual(report["invalid_records"], invalid)
                self.assertEqual(report["field_state_counts"]["annotated_observed"], observed)
                self.assertEqual(report["field_state_counts"]["unannotated"], unannotated)
                self.assertEqual(report["training_eligible_records"], 0)
                self.assertNotIn("NEVER_COPY_HIDDEN_TITLE", result.stdout)
                self.assertEqual(snapshot(base), before)

    def test_inspection_rejects_linked_inputs_before_reading_source_values(self):
        import os
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base, workspace = Path(scratch), Path(scratch) / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            target, link = base / "target", base / "linked"
            target.mkdir()
            source = target / "annotations.json"
            source.write_bytes((ROOT / "tests/fixtures/cord-annotations.json").read_bytes())
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(target), str(link))
            else:
                link.symlink_to(target, target_is_directory=True)
            before = snapshot(target)
            result = invoke("sources", "inspect", "--workspace", workspace, "--source", "cord-v2", "--input", link / source.name)
            self.assertEqual(result.returncode, 3)
            self.assertEqual(json.loads(result.stderr), {"error": "linked_destination"})
            self.assertEqual(result.stdout, "")
            self.assertEqual(snapshot(target), before)

    def test_inspection_reports_invalid_rows_without_disclosing_their_values(self):
        bundle = json.loads((ROOT / "tests/fixtures/cord-annotations.json").read_bytes())
        bundle["records"].append({"ground_truth": "PRIVATE_CUSTOMER_TEXT"})
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base, workspace = Path(scratch), Path(scratch) / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            path = base / "annotations.json"
            path.write_text(json.dumps(bundle), encoding="utf-8")
            before = snapshot(base)
            args = ("sources", "inspect", "--workspace", workspace, "--source", "cord-v2", "--input", path)
            result = invoke(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["inspected_records"], 2)
            self.assertEqual(report["invalid_records"], 1)
            self.assertEqual(report["supported_structure_records"], 1)
            self.assertEqual(report["exclusion_counts"], {"invalid_source_record": 1})
            self.assertNotIn("PRIVATE_CUSTOMER_TEXT", result.stdout + result.stderr)
            limited = invoke(*args, "--limit", 1)
            self.assertEqual(limited.returncode, 0)
            self.assertEqual(json.loads(limited.stdout)["provided_records"], 2)
            self.assertEqual(json.loads(limited.stdout)["inspected_records"], 1)
            self.assertEqual(snapshot(base), before)

    def test_inspection_invalid_options_and_bundles_are_safe_and_read_only(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base, workspace = Path(scratch), Path(scratch) / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            source = base / "annotations.json"
            source.write_bytes((ROOT / "tests/fixtures/cord-annotations.json").read_bytes())
            args = ("sources", "inspect", "--workspace", workspace, "--source", "cord-v2", "--input", source)
            for options, code in ((("--network",), 2), (("--seed", 42), 2), (("--limit", 0), 2), (("--limit", 101), 5)):
                before = snapshot(base)
                result = invoke(*args, *options)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn(scratch, result.stderr)
                self.assertEqual(snapshot(base), before)
            for payload, code in (("PRIVATE_CUSTOMER_TEXT", 4), ("[" * 3000 + "0" + "]" * 3000, 4),
                                  ('{"schema_version":"a","schema_version":"b"}', 4), ("X" * 1048577, 5)):
                source.write_text(payload)
                before = snapshot(base)
                result = invoke(*args)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("PRIVATE_CUSTOMER_TEXT", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(snapshot(base), before)
            bundle = json.loads((ROOT / "tests/fixtures/cord-annotations.json").read_bytes())
            bundle["split"] = "dev"
            source.write_text(json.dumps(bundle))
            self.assertEqual(invoke(*args).returncode, 4)
            bundle["split"] = "train"
            bundle["records"] *= 101
            source.write_text(json.dumps(bundle))
            self.assertEqual(invoke(*args).returncode, 5)

    def test_synthetic_inspection_never_relabels_renderer_truth_as_ocr(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            workspace = Path(scratch) / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            before = snapshot(workspace)
            result = invoke("sources", "inspect", "--workspace", workspace,
                            "--source", "synthetic-receipts-ocr", "--input",
                            ROOT / "tests/fixtures/synthetic-annotations.json")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["official_split"], "eval")
            self.assertEqual(report["canonical_candidate_fields"], 4)
            self.assertEqual(report["field_state_counts"]["annotated_observed"], 0)
            self.assertEqual(report["field_state_counts"]["unannotated"], 6)
            self.assertEqual(report["training_eligible_records"], 0)
            self.assertNotIn("NEVER_COPY_HIDDEN_TITLE", result.stdout + result.stderr)
            self.assertNotIn("12.00", result.stdout + result.stderr)
            self.assertEqual(snapshot(workspace), before)

    def test_cord_inspection_keeps_annotations_separate_from_training_gold(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            workspace = Path(scratch) / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            before = snapshot(workspace)
            source = ROOT / "tests/fixtures/cord-annotations.json"
            source_before = source.read_bytes()
            result = invoke("sources", "inspect", "--workspace", workspace,
                            "--source", "cord-v2", "--input", source, "--limit", 10)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["inspected_records"], 1)
            self.assertEqual(report["supported_structure_records"], 1)
            self.assertEqual(report["training_eligible_records"], 0)
            self.assertEqual(report["field_state_counts"]["annotated_observed"], 2)
            self.assertEqual(report["field_state_counts"]["unannotated"], 4)
            self.assertFalse(report["network_used"])
            self.assertNotIn("ITEM A 1L", result.stdout + result.stderr)
            self.assertNotIn("12.00", result.stdout + result.stderr)
            self.assertEqual(result.stderr, "")
            self.assertEqual(snapshot(workspace), before)
            self.assertEqual(source.read_bytes(), source_before)

    def test_missing_or_invalid_source_id_blocks_only_its_row(self):
        registry = json.loads((ROOT / "sources.yaml").read_bytes())
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base = Path(scratch)
            workspace = base / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            for identifier in (None, "private receipt text", [], {}):
                value = copy.deepcopy(registry)
                if identifier is None:
                    del value["sources"][0]["source_id"]
                else:
                    value["sources"][0]["source_id"] = identifier
                path = base / "registry.yaml"
                path.write_text(json.dumps(value), encoding="utf-8")
                before = snapshot(base)
                result = invoke("sources", "audit", "--workspace", workspace, "--registry", path)
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = json.loads(result.stdout)["sources"]
                self.assertEqual(len(rows), 10)
                self.assertEqual(rows[0], {"source_id": "invalid-0", "status": "blocked",
                                          "reason": "invalid_source", "field_coverage": []})
                self.assertEqual(rows[1]["status"], "pending")
                self.assertEqual(rows[1]["source_id"], "synthetic-receipts-ocr")
                self.assertEqual(result.stderr, "")
                self.assertEqual(snapshot(base), before)

    def test_offline_audit_keeps_every_candidate_blocked_without_changing_workspace(self):
        registry = ROOT / "sources.yaml"
        self.assertTrue(registry.is_file())
        expected = {"cord-v2", "synthetic-receipts-ocr", "sroie", "wildreceipt", "coru-receiptsense",
                    "receiptqa", "open-prices", "sepa", "open-food-facts", "private-pilot"}
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            workspace = Path(scratch) / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            before = snapshot(workspace)
            audit = invoke("sources", "audit", "--workspace", workspace, "--registry", registry)
            self.assertEqual(audit.returncode, 0, audit.stderr)
            result = json.loads(audit.stdout)
            self.assertFalse(result["network_used"])
            self.assertEqual({s["source_id"] for s in result["sources"]}, expected)
            self.assertTrue(all(s["status"] in ("pending", "excluded") for s in result["sources"]))
            self.assertEqual(snapshot(workspace), before)

    def test_source_failures_are_isolated_and_private_values_never_echoed(self):
        registry = json.loads((ROOT / "sources.yaml").read_bytes())
        with tempfile.TemporaryDirectory(prefix="receipt-lab-secret-") as scratch:
            base = Path(scratch)
            workspace = base / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            before = snapshot(workspace)
            for endpoint in ("http://127.0.0.1/secret", "https://10.1.2.3/private",
                             "https://user:password@example.org/", "https://example.org/?token=secret",
                             "https://localhost/private", "file:///private-value"):
                document = copy.deepcopy(registry)
                document["sources"][0]["allowed_endpoints"] = [endpoint]
                document["sources"][0]["reason"] = "private-receipt-text"
                path = base / "registry.yaml"
                path.write_text(json.dumps(document), encoding="utf-8")
                result = invoke("sources", "audit", "--workspace", workspace, "--registry", path)
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = json.loads(result.stdout)["sources"]
                self.assertEqual(rows[0]["status"], "blocked")
                self.assertEqual(rows[0]["reason"], "invalid_source")
                self.assertEqual(rows[1]["status"], "pending")
                self.assertNotIn("private-receipt-text", result.stdout + result.stderr)
                self.assertNotIn(endpoint, result.stdout + result.stderr)
                self.assertEqual(snapshot(workspace), before)

    def test_malformed_budget_network_and_incomplete_workspace_fail_closed(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base = Path(scratch)
            workspace = base / "v1"
            self.assertEqual(invoke("init", "--workspace", workspace).returncode, 0)
            registry = base / "bad.yaml"
            for payload, code in (("sources: []", 4), ("X" * (1048576 + 1), 5),
                                  ("[" * 3000 + "0" + "]" * 3000, 4)):
                registry.write_text(payload)
                before = snapshot(workspace)
                result = invoke("sources", "audit", "--workspace", workspace, "--registry", registry)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn(scratch, result.stderr)
                self.assertEqual(snapshot(workspace), before)
            result = invoke("sources", "audit", "--workspace", workspace,
                            "--registry", ROOT / "sources.yaml", "--network")
            self.assertEqual(result.returncode, 3)
            self.assertEqual(json.loads(result.stderr)["error"], "network_stage_unavailable")
            (workspace / ".incomplete").write_text("Interrupted")
            before = snapshot(workspace)
            result = invoke("sources", "audit", "--workspace", workspace, "--registry", ROOT / "sources.yaml")
            self.assertEqual(result.returncode, 4)
            self.assertEqual(snapshot(workspace), before)

    def test_unexpected_files_and_manifest_links_are_never_accepted(self):
        import os
        from receipt_lab.workspace import initialize
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base = Path(scratch)
            workspace = base / "v1"
            initialize(workspace)
            (workspace / "unexpected.txt").write_text("private-value")
            before = snapshot(workspace)
            result = invoke("sources", "audit", "--workspace", workspace, "--registry", ROOT / "sources.yaml")
            self.assertEqual(result.returncode, 4)
            self.assertEqual(snapshot(workspace), before)
            # A linked workspace itself is rejected before reading its manifest.
            link = base / "linked"
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(workspace), str(link))
            else:
                link.symlink_to(workspace, target_is_directory=True)
            result = invoke("sources", "audit", "--workspace", link, "--registry", ROOT / "sources.yaml")
            self.assertEqual(result.returncode, 3)
            self.assertEqual(snapshot(workspace), before)


class AdapterMappings(unittest.TestCase):
    def test_cord_subgroup_relations_are_not_assumed_from_group_id_alone(self):
        from receipt_lab.adapters.cord import adapt
        line = {"category": "menu.nm", "group_id": 1, "sub_group_id": 0, "words": [{"text": "ITEM"}]}
        mapping = adapt({"ground_truth": json.dumps({"valid_line": [line]})}, "train")
        self.assertIn("unverified_subgroup_structure", mapping.blockers)

    def test_cord_blank_and_missing_annotations_are_not_confident_nulls(self):
        from receipt_lab.adapters.cord import adapt
        record = {"ground_truth": json.dumps({"valid_line": [
            {"category": "menu.nm", "group_id": 1, "words": [{"text": ""}]}]})}
        mapping = adapt(record, "train")
        self.assertTrue(all(field.state == "unannotated" for field in mapping.fields))
        self.assertTrue(all(field.state != "known_absent" for field in mapping.fields))

    def test_cord_does_not_infer_quantity_or_apply_an_item_discount(self):
        from receipt_lab.adapters.cord import adapt
        record = {"ground_truth": json.dumps({"valid_line": [
            {"category": "menu.nm", "group_id": 1, "words": [{"text": "LCHE 1L"}]},
            {"category": "menu.price", "group_id": 1, "words": [{"text": "8.00"}]},
            {"category": "menu.discountprice", "group_id": 1, "words": [{"text": "2.00"}]}]})}
        before = copy.deepcopy(record)
        mapping = adapt(record, "validation")
        fields = {f.pointer: f for f in mapping.fields}
        self.assertEqual(fields["/items/0/descripcion"].observed_tokens, ("LCHE 1L",))
        self.assertEqual(fields["/items/0/importe_raw"].observed_tokens, ("8.00",))
        self.assertEqual(fields["/items/0/cantidad_raw"].state, "unannotated")
        self.assertEqual(fields["/descuentos_raw"].state, "unannotated")
        self.assertIn("unsupported_item_structure", mapping.blockers)
        self.assertEqual(record, before)

    def test_cord_duplicate_roles_and_missing_groups_are_explicit_blockers(self):
        from receipt_lab.adapters.cord import adapt
        lines = [{"category": "menu.price", "group_id": 1, "words": [{"text": "0.00"}]}]
        mapping = adapt({"ground_truth": json.dumps({"valid_line": lines + lines})}, "test")
        field = next(f for f in mapping.fields if f.role == "item_amount")
        self.assertEqual(field.state, "ambiguous_role")
        self.assertIn("ambiguous_annotation_role", mapping.blockers)
        del lines[0]["group_id"]
        mapping = adapt({"ground_truth": json.dumps({"valid_line": lines})}, "test")
        self.assertIn("missing_group_id", mapping.blockers)
        self.assertEqual(next(f for f in mapping.fields if f.role == "item_amount").observed_tokens, ("0.00",))

    def test_synthetic_canonical_precision_zero_and_hidden_title_are_preserved_safely(self):
        from receipt_lab.adapters.synthetic_receipts import adapt
        record = {"split_policy": "train", "full_text": "printed 12.00", "words": "renderer labels",
                  "fields": '{"lines":[{"name":"LCHE 1L","qty":null,"unit_price":12.00,"total":0,"source_title":"DO_NOT_LEAK"}],"total":0}'}
        before = copy.deepcopy(record)
        mapping = adapt(record, "train")
        fields = {f.pointer: f for f in mapping.fields}
        self.assertEqual(fields["/items/0/precio_unitario_raw"].canonical_value, {"type": "json_number", "value": "12.00"})
        self.assertEqual(fields["/items/0/importe_raw"].canonical_value, {"type": "json_number", "value": "0"})
        self.assertIsNone(fields["/items/0/cantidad_raw"].canonical_value)
        self.assertTrue(all(f.state == "unannotated" and not f.observed_tokens for f in mapping.fields))
        self.assertNotIn("DO_NOT_LEAK", repr(mapping))
        self.assertNotIn("printed 12.00", repr(mapping))
        self.assertEqual(record, before)

    def test_synthetic_official_split_and_unsupported_fields_do_not_silently_pass(self):
        from receipt_lab.adapters.synthetic_receipts import adapt
        row = {"split_policy": "train", "fields": '{"lines":[{"name":"ITEM","total":2,"discount":1}]}'}
        mapping = adapt(row, "eval")
        self.assertIn("split_policy_unverified", mapping.blockers)
        self.assertIn("unsupported_item_structure", mapping.blockers)
        self.assertEqual(mapping.split, "eval")


if __name__ == "__main__":
    unittest.main()
