import copy
import json
from pathlib import Path
import tempfile
import unittest

from tests.test_cli import CLI, ROOT, invoke, snapshot


class SourcesCLI(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
