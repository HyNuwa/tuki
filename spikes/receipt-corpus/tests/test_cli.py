import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "cli.py"


def invoke(*arguments, cwd=None):
    return subprocess.run([sys.executable, "-B", str(CLI), *map(str, arguments)],
                          capture_output=True, text=True, encoding="utf-8", cwd=cwd)


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


class WorkspaceCLI(unittest.TestCase):
    def test_nonexecutable_path_entry_does_not_shadow_later_git(self):
        from receipt_lab.workspace import initialize
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            root = Path(scratch)
            (root / "HEAD").write_text("ordinary document\n")
            (root / "objects").mkdir()
            blocked = root / "first-path-entry"
            blocked.mkdir()
            candidate = blocked / ("git.exe" if os.name == "nt" else "git")
            candidate.write_bytes(b"not an executable")
            candidate.chmod(0o600)
            before = snapshot(root)
            actual_access = os.access

            def access(path, mode):
                # Windows cannot express POSIX execute bits; inject that OS result only.
                if os.name == "nt" and Path(path) == candidate and mode == os.X_OK:
                    return False
                return actual_access(path, mode)

            with patch.dict(os.environ, {"PATH": str(blocked) + os.pathsep + os.environ["PATH"]}), patch("os.access", side_effect=access):
                self.assertEqual(initialize(root / "new")["status"], "initialized")
            for path, digest in before.items():
                self.assertEqual(hashlib.sha256((root / path).read_bytes()).hexdigest(), digest)

    def test_unavailable_git_probe_preserves_ambiguous_destination_and_prior_bytes(self):
        from receipt_lab.workspace import LabError, initialize
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            root = Path(scratch)
            (root / "HEAD").write_text("ordinary document\n")
            (root / "objects").mkdir()
            before = snapshot(root)
            actual_access = os.access
            with (
                patch("os.access", side_effect=lambda path, mode: Path(path) != root / "objects" and actual_access(path, mode)),
                patch("subprocess.run", return_value=subprocess.CompletedProcess([], 128)),
            ):
                with self.assertRaises(LabError):
                    initialize(root / "new")
            self.assertEqual(snapshot(root), before)
            self.assertFalse((root / "new").exists())
            with patch("os.scandir", side_effect=PermissionError("private-path")):
                with self.assertRaises(LabError):
                    initialize(root / "new")
            self.assertEqual(snapshot(root), before)
            for failure in (OSError("private-path"), subprocess.TimeoutExpired("git", 5)):
                with self.subTest(failure=type(failure).__name__):
                    with patch("subprocess.run", side_effect=failure):
                        with self.assertRaises(LabError) as error:
                            initialize(root / "new")
                    self.assertEqual(error.exception.code, "git_inspection_unavailable")
                    self.assertEqual(error.exception.exit_code, 3)
                    self.assertEqual(snapshot(root), before)
                    self.assertFalse((root / "new").exists())

    def test_ordinary_head_and_objects_names_allow_workspace_and_offline_audit(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            ordinary = Path(scratch)
            (ordinary / "HEAD").write_text("ordinary non-git document\n")
            (ordinary / "objects").mkdir()
            (ordinary / "git.exe").write_bytes(b"not an executable")
            existing = snapshot(ordinary)
            workspace = ordinary / "new"
            initialized = invoke("init", "--workspace", workspace, cwd=ordinary)
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            self.assertEqual(initialized.stderr, "")
            self.assertEqual(json.loads(initialized.stdout)["status"], "initialized")
            for path, digest in existing.items():
                self.assertEqual(hashlib.sha256((ordinary / path).read_bytes()).hexdigest(), digest)
            before = snapshot(ordinary)
            audit = invoke("sources", "audit", "--workspace", workspace, "--registry", ROOT / "sources.yaml")
            self.assertEqual(audit.returncode, 0, audit.stderr)
            self.assertEqual(json.loads(audit.stdout)["status"], "audited")
            self.assertEqual(snapshot(ordinary), before)

    def test_bare_git_storage_is_rejected_without_changing_repository_bytes(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            repository = Path(scratch) / "storage-with-spaces"
            result = subprocess.run(["git", "-c", "init.templateDir=", "-c", "init.defaultBranch=main",
                                     "init", "--bare", str(repository)], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            before = snapshot(repository)
            result = invoke("init", "--workspace", repository / "new")
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(json.loads(result.stderr), {"error": "git_destination"})
            self.assertEqual(result.stdout, "")
            self.assertFalse((repository / "new").exists())
            self.assertEqual(snapshot(repository), before)

    def test_git_destinations_and_link_ancestors_are_rejected_without_writes(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base = Path(scratch)
            for kind in ("directory", "worktree"):
                repository = base / kind
                repository.mkdir()
                if kind == "directory":
                    (repository / ".git").mkdir()
                else:
                    (repository / ".git").write_text("gitdir: elsewhere\n")
                before = snapshot(base)
                result = invoke("init", "--workspace", repository / "new")
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertEqual(json.loads(result.stderr)["error"], "git_destination")
                self.assertFalse((repository / "new").exists())
                self.assertEqual(snapshot(base), before)
            target, link = base / "target", base / "link"
            target.mkdir()
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(target), str(link))
            else:
                link.symlink_to(target, target_is_directory=True)
            result = invoke("init", "--workspace", link / "new")
            self.assertEqual(result.returncode, 3)
            self.assertEqual(json.loads(result.stderr)["error"], "linked_destination")
            self.assertEqual(list(target.iterdir()), [])

    def test_incompatible_flags_and_unknown_commands_have_no_effect_or_input_echo(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-secret-") as scratch:
            output = Path(scratch) / "new"
            for extra in (("--network",), ("--work", "private-value"),
                          ("--seed", "42"), ("--output", "private-value")):
                result = invoke("init", "--workspace", output, *extra)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(json.loads(result.stderr), {"error": "invalid_arguments"})
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())
            result = invoke("private-receipt-text", "--workspace", output)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("private-receipt-text", result.stderr)

    def test_interrupted_commit_remains_incomplete_and_preserves_existing_workspace(self):
        from receipt_lab.workspace import initialize
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            base = Path(scratch)
            initialize(base / "good")
            before = snapshot(base / "good")
            with patch("os.link", side_effect=OSError("private-value")):
                with self.assertRaises(OSError):
                    initialize(base / "interrupted")
            self.assertEqual(snapshot(base / "good"), before)
            self.assertTrue((base / "interrupted" / ".incomplete").is_file())
            self.assertFalse((base / "interrupted" / "workspace.json").exists())
            failed = invoke("init", "--workspace", base / "interrupted")
            self.assertEqual(failed.returncode, 3)

    def test_init_help_remains_available_and_new_audit_flags_do_not_apply_to_init(self):
        help_result = invoke("init", "--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("--workspace", help_result.stdout)
        self.assertNotIn("--registry", help_result.stdout)
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            root = Path(scratch) / "new"
            result = invoke("init", "--workspace", root, "--registry", "private-value")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(list(Path(scratch).iterdir()), [])

    def test_init_declares_limits_and_rejects_overwrite_without_changing_bytes(self):
        with tempfile.TemporaryDirectory(prefix="receipt-lab-test-") as scratch:
            workspace = Path(scratch) / "v1"
            first = invoke("init", "--workspace", workspace)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(first.stderr, "")
            self.assertEqual(json.loads(first.stdout)["status"], "initialized")
            manifest = json.loads((workspace / "workspace.json").read_bytes())
            self.assertEqual(manifest["schema_version"], "receipt-lab-workspace.v1")
            self.assertEqual(manifest["policy"]["seed"], 42)
            self.assertEqual(manifest["policy"]["source_max_bytes"], 52428800)
            self.assertEqual(manifest["policy"]["invocation_max_bytes"], 209715200)
            before = snapshot(workspace)
            second = invoke("init", "--workspace", workspace)
            self.assertEqual(second.returncode, 3)
            self.assertEqual(json.loads(second.stderr)["error"], "destination_exists")
            self.assertEqual(second.stdout, "")
            self.assertNotIn(scratch, second.stderr)
            self.assertEqual(snapshot(workspace), before)


if __name__ == "__main__":
    unittest.main()
