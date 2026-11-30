"""Run the unchanged literal experiment with a pinned Qwen3.5-2B Q8_0 model."""
import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import psutil

import literal

MODEL_SHA256 = "e8bf47d40c5ba68baf8f3e503ee36710da6e8641cb0a670a508cff5b3f0cfbf7"
MODEL_BYTES = 2012012448
MODEL_URL = "https://registry.ollama.ai/v2/library/qwen3.5/blobs/sha256:" + MODEL_SHA256
MODEL_NAME = "qwen3.5-2b-q8_0.gguf"
MIN_HOST_AVAILABLE = 4 * 1024**3


def acquire(root):
    root = root.resolve()
    if any((parent / ".git").exists() for parent in (root, *root.parents)):
        raise ValueError("model_root_must_be_outside_git")
    root.mkdir(parents=True, exist_ok=True)
    path = root / MODEL_NAME
    if not path.exists():
        partial = path.with_suffix(".gguf.partial")
        request = urllib.request.Request(MODEL_URL, headers={"User-Agent": "tuki-synthetic-qwen-comparison"})
        count = 0
        with urllib.request.urlopen(request, timeout=120) as source, partial.open("wb") as output:
            while chunk := source.read(1024 * 1024):
                count += len(chunk)
                if count > MODEL_BYTES:
                    raise ValueError("model_size_exceeded")
                output.write(chunk)
        verify(partial)
        partial.replace(path)
    verify(path)
    manifest = {"model": "Qwen3.5-2B", "distribution": "Official Ollama library qwen3.5:2b-q8_0; not Qwen-authored quantization",
                "bytes": MODEL_BYTES, "sha256": MODEL_SHA256, "url": MODEL_URL}
    (root / "qwen-2b-artifact.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest), flush=True)


def verify(path):
    if path.stat().st_size != MODEL_BYTES:
        raise ValueError("model_size_mismatch")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != MODEL_SHA256:
            raise ValueError("model_hash_mismatch")


def comparison_hashes():
    return ORIGINAL_HASHES() | {"compare_2b.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                               "model_2b_sha256": MODEL_SHA256}


ORIGINAL_HASHES = literal.source_hashes


def require_host_headroom(available):
    if available < MIN_HOST_AVAILABLE:
        raise RuntimeError(f"insufficient_host_headroom: available={available}; safety_threshold={MIN_HOST_AVAILABLE}; model_not_started")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Existing isolated runtime/model directory outside Git.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--acquire", action="store_true", help="Download and verify the pinned text-only model; do not infer.")
    modes.add_argument("--freeze-only", action="store_true")
    parser.add_argument("--split", choices=("development", "heldout"),
                        help="Experiment only; defaults to development when not acquiring.")
    parser.add_argument("--freeze", type=Path, help="Experiment freeze manifest; incompatible with --acquire.")
    parser.add_argument("--output", type=Path, help="New experiment output directory; incompatible with --acquire.")
    args = parser.parse_args()
    if args.acquire:
        if any(value is not None for value in (args.output, args.split, args.freeze)):
            parser.error("--acquire cannot be combined with --output, --split or --freeze")
        acquire(args.root)
        return 0
    args.split = args.split or "development"
    if args.output is None:
        parser.error("--output is required unless --acquire is selected")
    if args.split == "heldout" and not args.freeze_only and args.freeze is None:
        parser.error("--freeze is required for the reused challenge set")
    available = None if args.freeze_only else psutil.virtual_memory().available
    if available is not None:
        require_host_headroom(available)
    # Process-local configuration only; existing source, schema and prompts stay unchanged.
    literal.MODEL_HASH = MODEL_SHA256
    literal.source_hashes = comparison_hashes
    args.server = args.root / "llama/llama-server.exe"
    args.model = args.root / MODEL_NAME
    outcome = literal.run(args)
    if not args.freeze_only:
        metadata_path = args.output / "metadata.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata.update(model_name="Qwen3.5-2B Q8_0", available_host_ram_before=available,
                        heldout_status="Previously published fixtures reused for model comparison; not fresh held-out validation.",
                        comparison_note="Prompt, schema, cases, evaluator and inference settings are unchanged; host load is not controlled.")
        metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        print(json.dumps({"comparison_model": "Qwen3.5-2B Q8_0", "reused_fixture_set": True}), flush=True)
    return outcome


if __name__ == "__main__":
    raise SystemExit(main())
