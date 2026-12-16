"""Diagnostic runner for simplified receipt schema v2 with partial-output capture.

Uses the OpenAI-compatible local llama-server endpoint directly (without Instructor
swallowing truncated completions) so max_tokens cutoffs preserve raw partial output
for repetition-loop diagnosis. Leaves frozen v1 artifacts untouched.
"""
import argparse
import hashlib
import json
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import httpx2
import psutil
from openai import OpenAI
from pydantic import ValidationError

from deterministic_v2 import assemble_literal_receipt
from literal import CASES, evaluate, normalize_receipt
from literal_v2 import SimplifiedLiteralReceipt, load_v2_prompt, schema_v2_sha256

HERE = Path(__file__).resolve().parent
MAX_RAW_CAPTURE_CHARS = 8000


def load_cases(split: str) -> list[dict]:
    if split == "development":
        return CASES
    return json.loads((HERE / "literal-heldout.json").read_text(encoding="utf-8"))


def build_request_payload(
    case: dict,
    prompt: str,
    *,
    max_tokens: int,
    repeat_penalty: float,
) -> dict:
    user_payload = {
        "ocr_lines": [
            {"line_id": f"L{i + 1}", "text": text}
            for i, text in enumerate(case["lines"])
        ]
    }
    return {
        "model": "local-qwen",
        "temperature": 0,
        "seed": 0,
        "max_tokens": max_tokens,
        "extra_body": {"repeat_penalty": repeat_penalty},
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "SimplifiedLiteralReceipt",
                "strict": True,
                "schema": SimplifiedLiteralReceipt.model_json_schema(),
            },
        },
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
    }


def evaluate_completion(
    case: dict,
    raw_content: str | None,
    finish_reason: str | None,
    *,
    usage: dict | None = None,
    normalizer=normalize_receipt,
) -> dict:
    """Validate simplified v2 output, assemble v1 receipt, or preserve partial output."""
    text = raw_content or ""
    row: dict = {
        "id": case["id"],
        "finish_reason": finish_reason,
        "raw_content_chars": len(text),
        "usage": usage,
    }
    if finish_reason == "length":
        row.update(
            schema_valid=False,
            error_type="IncompleteOutput",
            error="Completion stopped at max_tokens length limit.",
            raw_content=text[:MAX_RAW_CAPTURE_CHARS],
        )
        return row
    try:
        simplified = SimplifiedLiteralReceipt.model_validate_json(text)
    except (ValidationError, ValueError) as exc:
        row.update(
            schema_valid=False,
            error_type=type(exc).__name__,
            error=str(exc)[:1500],
            raw_content=text[:MAX_RAW_CAPTURE_CHARS],
        )
        return row

    try:
        assembled, diagnostics = assemble_literal_receipt(simplified, case["lines"])
    except ValueError as exc:
        row.update(
            schema_valid=False,
            error_type="AssemblyError",
            error=str(exc)[:1500],
            simplified=simplified.model_dump(),
        )
        return row

    norm_start = time.perf_counter()
    normalized = normalizer(assembled)
    norm_seconds = round(time.perf_counter() - norm_start, 3)
    row.update(
        schema_valid=True,
        simplified=simplified.model_dump(),
        diagnostics=diagnostics,
        raw=assembled.model_dump(),
        normalized=normalized,
        evaluation=evaluate(case, assembled, normalized),
        normalization_seconds=norm_seconds,
    )
    return row


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run(args: argparse.Namespace) -> int:
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite existing output directory: {args.output}")
    cases = load_cases(args.split)
    prompt = load_v2_prompt()
    args.output.mkdir(parents=True, exist_ok=False)

    port = _free_port()
    command = [
        str(args.server),
        "-m", str(args.model),
        "--host", "127.0.0.1",
        "--port", str(port),
        "-c", "4096",
        "-ngl", "0",
        "-t", "2",
        "-tb", "2",
        "-np", "1",
        "--reasoning", "off",
        "--reasoning-budget", "0",
        "--no-webui",
    ]
    rows: list[dict] = []
    memory_samples: list[int] = []
    started = time.perf_counter()
    with (args.output / "server.log").open("wb") as log_file:
        process = subprocess.Popen(command, stdout=log_file, stderr=subprocess.STDOUT)
        try:
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError(f"server_exited:{process.returncode}")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as resp:
                        if resp.status == 200:
                            break
                except Exception:
                    time.sleep(0.5)
            else:
                raise RuntimeError("server_start_timeout")
            load_seconds = round(time.perf_counter() - started, 3)
            client = OpenAI(
                base_url=f"http://127.0.0.1:{port}/v1",
                api_key="local",
                max_retries=0,
                http_client=httpx2.Client(trust_env=False, follow_redirects=False, timeout=120),
            )
            for case in cases:
                tick = time.perf_counter()
                payload = build_request_payload(
                    case,
                    prompt,
                    max_tokens=args.max_tokens,
                    repeat_penalty=args.repeat_penalty,
                )
                try:
                    completion = client.chat.completions.create(**payload)
                    inference_seconds = round(time.perf_counter() - tick, 3)
                    choice = completion.choices[0]
                    usage = completion.usage.model_dump() if completion.usage else None
                    row = evaluate_completion(
                        case,
                        choice.message.content,
                        choice.finish_reason,
                        usage=usage,
                    )
                    row["inference_seconds"] = inference_seconds
                except Exception as exc:
                    row = {
                        "id": case["id"],
                        "schema_valid": False,
                        "error_type": type(exc).__name__,
                        "error": str(exc)[:1500],
                    }
                row["seconds"] = round(time.perf_counter() - tick, 3)
                memory_samples.append(psutil.Process(process.pid).memory_info().rss)
                rows.append(row)
                (args.output / "results.json").write_text(
                    json.dumps(rows, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                print(
                    json.dumps({
                        k: row.get(k)
                        for k in ("id", "schema_valid", "finish_reason", "seconds", "evaluation", "error_type")
                    }),
                    flush=True,
                )
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)

    metadata = {
        "schema_version": "literal-simplified.v2",
        "split": args.split,
        "schema_v2_sha256": schema_v2_sha256(),
        "prompt_v2_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "max_tokens": args.max_tokens,
        "repeat_penalty": args.repeat_penalty,
        "load_seconds": load_seconds,
        "max_sampled_server_rss_bytes": max(memory_samples) if memory_samples else 0,
        "note": "Diagnostic v2 experiment; does not modify frozen v1 schema or training corpus.",
    }
    (args.output / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0 if all(r.get("evaluation", {}).get("passed", False) for r in rows) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=("development", "heldout"), default="heldout")
    parser.add_argument("--max-tokens", type=int, default=1200)
    parser.add_argument("--repeat-penalty", type=float, default=1.15)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
