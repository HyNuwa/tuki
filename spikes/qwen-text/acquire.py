import argparse
import hashlib
import json
import urllib.request
import zipfile
from pathlib import Path

parser = argparse.ArgumentParser(description="Acquire pinned CPU experiment artifacts outside any Git workspace.")
parser.add_argument("--root", type=Path, required=True)
ROOT = parser.parse_args().root.resolve()
if any((parent / ".git").exists() for parent in (ROOT, *ROOT.parents)):
    raise RuntimeError("artifact_root_must_be_outside_git")
ROOT.mkdir(parents=True, exist_ok=True)
ARTIFACTS = [
    ("llama.zip", "https://github.com/ggml-org/llama.cpp/releases/download/b12359/llama-b12359-bin-win-cpu-x64.zip", 25097509,
     "837c1655e87df3b66989f4be33a792a1399c785bf259038dc75c900096683e69"),
    ("qwen3.5-0.8b-q8_0.gguf", "https://registry.ollama.ai/v2/library/qwen3.5/blobs/sha256:889ea3b9143cdc32146c7d530ce5f3d452ec18069086f6f4167ce9ae72a9691f", 811843520,
     "889ea3b9143cdc32146c7d530ce5f3d452ec18069086f6f4167ce9ae72a9691f"),
]
verified = []
for name, url, size, digest in ARTIFACTS:
    target = ROOT / name
    if not target.exists():
        partial = target.with_suffix(target.suffix + ".partial")
        request = urllib.request.Request(url, headers={"User-Agent": "tuki-synthetic-qwen-spike"})
        with urllib.request.urlopen(request, timeout=120) as source, partial.open("wb") as output:
            while chunk := source.read(1024 * 1024):
                output.write(chunk)
        with partial.open("rb") as source:
            actual = hashlib.file_digest(source, "sha256").hexdigest()
        if partial.stat().st_size != size or actual != digest:
            raise RuntimeError(f"integrity_failure:{name}")
        partial.replace(target)
    with target.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if target.stat().st_size != size or actual != digest:
        raise RuntimeError(f"integrity_failure:{name}")
    verified.append({"file": name, "source": url, "bytes": size, "sha256": actual})
    print(f"verified {name}: {size} bytes", flush=True)
destination = (ROOT / "llama").resolve()
destination.mkdir(exist_ok=True)
with zipfile.ZipFile(ROOT / "llama.zip") as archive:
    for item in archive.infolist():
        path = (destination / item.filename).resolve()
        if not path.is_relative_to(destination) or item.filename.startswith(("/", "\\")):
            raise RuntimeError("unsafe_archive_path")
    archive.extractall(destination)
(ROOT / "artifacts.json").write_text(json.dumps(verified, indent=2), encoding="utf-8")
print("acquisition_complete", flush=True)
