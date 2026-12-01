"""New, immutable, outside-Git workspaces. Never a general file writer."""

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import re
import uuid


POLICY = {
    "seed": 42,
    "source_max_documents": 100,
    "source_max_bytes": 50 * 1024 * 1024,
    "invocation_max_bytes": 200 * 1024 * 1024,
    "local_jobs": 1,
    "run_max_seconds": 4 * 60 * 60,
    "scale_up_min_free_bytes": 12 * 1024**3,
    "network_default": False,
}


class LabError(Exception):
    """Only stable codes cross the CLI; exception details are never emitted."""

    def __init__(self, code, exit_code):
        self.code, self.exit_code = code, exit_code
        super().__init__(code)


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True,
                       allow_nan=False, indent=2) + "\n").encode("utf-8")


def is_git_storage(directory):
    """Ask Git to validate ambiguous storage names, without repository discovery."""
    if not ((directory / "HEAD").is_file() and (directory / "objects").is_dir()):
        return False
    name = "git.exe" if os.name == "nt" else "git"
    executable = next((str(Path(folder) / name) for folder in os.get_exec_path()
                       if Path(folder).is_absolute() and Path(folder).resolve() != Path.cwd().resolve()
                       and (Path(folder) / name).is_file()
                       and os.access(Path(folder) / name, os.X_OK)), None)
    if executable is None:
        raise LabError("git_inspection_unavailable", 3)
    environment = {key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR") if key in os.environ}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    try:
        if not os.access(directory / "objects", os.R_OK | os.X_OK):
            raise LabError("git_inspection_unavailable", 3)
        with os.scandir(directory / "objects") as entries:
            next(entries, None)
        result = subprocess.run([executable, "rev-parse", "--resolve-git-dir", str(directory)],
                                env=environment, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        raise LabError("git_inspection_unavailable", 3) from None
    if result.returncode not in (0, 128):
        raise LabError("git_inspection_unavailable", 3)
    return result.returncode == 0


def checked_path(destination, *, allow_git=False):
    root = Path(destination)
    if not root.is_absolute() or ".." in root.parts:
        raise LabError("absolute_destination_required", 3)
    if os.name == "nt" and (str(root).startswith("\\\\") or ":" in str(root)[2:]):
        raise LabError("local_destination_required", 3)
    for part in (*reversed(root.parents), root):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise LabError("linked_destination", 3)
        if not allow_git and ((part / ".git").exists() or (part / ".git").is_symlink()
                              or part.name == ".git" or is_git_storage(part)):
            raise LabError("git_destination", 3)
    return root.resolve()


def read_workspace(destination):
    root = checked_path(destination)
    if not root.is_dir():
        raise LabError("workspace_missing", 3)
    entries = {p.name for p in root.iterdir()}
    if "workspace.json" not in entries or entries - {"workspace.json", ".runs-owner.json", "runs"}:
        raise LabError("workspace_incomplete_or_unexpected", 4)
    manifest = root / "workspace.json"
    checked_path(manifest)
    if manifest.stat().st_size > 16384:
        raise LabError("workspace_invalid", 4)
    expected = encoded({"schema_version": "receipt-lab-workspace.v1", "policy": POLICY})
    if manifest.read_bytes() != expected:
        raise LabError("workspace_invalid", 4)
    owner = root / ".runs-owner.json"
    if "runs" in entries and ".runs-owner.json" not in entries:
        raise LabError("workspace_incomplete_or_unexpected", 4)
    if ".runs-owner.json" in entries:
        checked_path(owner)
        if owner.read_bytes() != encoded({"schema_version": "lab-runs.v1", "workspace_sha256": hashlib.sha256(expected).hexdigest()}):
            raise LabError("workspace_invalid", 4)
    if "runs" in entries and not checked_path(root / "runs").is_dir():
        raise LabError("workspace_invalid", 4)
    return root


def atomic_new(path, payload):
    """Publish complete bytes exclusively; clean up only this call's own temporary."""
    temporary = path.with_name(".new-" + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def run_location(workspace, run_id):
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,95}", run_id):
        raise LabError("invalid_run_id", 2)
    root = read_workspace(workspace)
    return root / "runs" / run_id


def publish_run(workspace, run_id, files, metadata=None):
    directory = run_location(workspace, run_id)
    if directory.exists():
        raise LabError("destination_exists", 3)
    if not files or len(files) > 1024 or sum(len(value) for value in files.values()) > POLICY["invocation_max_bytes"]:
        raise LabError("artifact_budget_exceeded", 5)
    for name, value in files.items():
        parts = name.split("/")
        if (not isinstance(value, bytes) or any(not re.fullmatch(r"[a-zA-Z0-9_.-]+", p) or p in (".", "..") for p in parts)
                or name in ("manifest.json", ".incomplete") or name.startswith(".")):
            raise LabError("invalid_artifact_path", 4)
    manifest = encoded({"schema_version": "lab-run.v1", "run_id": run_id, "metadata": metadata or {},
                        "files": {name: {"sha256": hashlib.sha256(value).hexdigest(), "bytes": len(value)} for name, value in sorted(files.items())}})
    root = directory.parent.parent
    owner = root / ".runs-owner.json"
    if not owner.exists():
        atomic_new(owner, encoded({"schema_version": "lab-runs.v1", "workspace_sha256": hashlib.sha256((root / "workspace.json").read_bytes()).hexdigest()}))
    directory.parent.mkdir(exist_ok=True)
    directory.mkdir()
    (directory / ".incomplete").write_bytes(b"lab-run-attempt.v1\n")
    for name, payload in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_new(path, payload)
    atomic_new(directory / "manifest.json", manifest)
    (directory / ".incomplete").unlink()
    return directory


def read_json(path):
    from receipt_lab.sources import unique_object
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            raise LabError("artifact_budget_exceeded", 5)
        return json.loads(path.read_bytes(), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RecursionError):
        raise LabError("invalid_artifact", 4) from None


def read_run(workspace, run_id):
    directory = checked_path(run_location(workspace, run_id))
    try:
        if (directory / ".incomplete").exists():
            raise LabError("incomplete_run", 4)
        manifest = read_json(directory / "manifest.json")
        if manifest["schema_version"] != "lab-run.v1" or manifest["run_id"] != run_id:
            raise ValueError("manifest")
        files = manifest["files"]
        if not isinstance(files, dict) or not 1 <= len(files) <= 1024:
            raise ValueError("files")
        expected = {"manifest.json", *files}
        actual = set()
        total = 0
        for path in directory.rglob("*"):
            checked_path(path)
            if path.is_file():
                actual.add(path.relative_to(directory).as_posix())
        if actual != expected:
            raise ValueError("inventory")
        for name, entry in files.items():
            if any(part in ("", ".", "..") for part in name.split("/")) or ":" in name or "\\" in name:
                raise ValueError("path")
            path = directory / name
            total += path.stat().st_size
            if total > POLICY["invocation_max_bytes"] or path.stat().st_size != entry["bytes"]:
                raise ValueError("size")
            if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                raise ValueError("hash")
        return directory, manifest
    except (KeyError, TypeError, ValueError, OSError):
        raise LabError("invalid_artifact", 4) from None


def initialize(destination):
    root = checked_path(destination)
    if root.exists():
        raise LabError("destination_exists", 3)
    payload = encoded({"schema_version": "receipt-lab-workspace.v1", "policy": POLICY})
    root.mkdir()
    marker = root / ".incomplete"
    marker.write_bytes(b"receipt-lab-attempt.v1\n")
    temporary = root / (".workspace-" + uuid.uuid4().hex + ".tmp")
    with temporary.open("xb") as output:
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())
    # Link publishes a complete file with exclusive-create semantics, not overwrite.
    os.link(temporary, root / "workspace.json")
    temporary.unlink()
    marker.unlink()
    return {"status": "initialized", "workspace_id": hashlib.sha256(payload).hexdigest()}
