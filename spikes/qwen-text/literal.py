"""Literal-only synthetic experiment; no enrichment or production integration."""
import argparse
import hashlib
import json
import re
import socket
import subprocess
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

import httpx2
import instructor
import psutil
from openai import OpenAI
from pydantic import Field
from tenacity import Retrying, stop_after_attempt

from run import CASES, StrictModel, numeric_equal

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
MODEL_HASH = "889ea3b9143cdc32146c7d530ce5f3d452ec18069086f6f4167ce9ae72a9691f"


class LiteralItem(StrictModel):
    descripcion: str = Field(description="Product description copied from OCR, excluding quantity/prices.")
    cantidad_raw: str | None = Field(description="Printed purchased quantity, copied exactly, or null.")
    precio_unitario_raw: str | None = Field(description="Printed unit price, copied exactly, or null.")
    importe_raw: str | None = Field(description="Printed line amount, copied exactly, or null.")
    line_ids: list[str]


class LiteralReceipt(StrictModel):
    items: list[LiteralItem] = Field(min_length=1)
    descuentos_raw: str | None = Field(description="Explicit general discount amount, or null.")
    total_raw: str | None = Field(description="Explicit receipt total, or null if unreadable/absent.")


def supported_literal(value, text):
    return value is None or bool(value) and re.search(r"(?<![\w.,])" + re.escape(value) + r"(?![\w.,])", text) is not None


def normalize_batch(fields):
    cli = REPO / "node_modules/.pnpm/tsx@4.23.15/node_modules/tsx/dist/cli.mjs"
    result = subprocess.run(["node", str(cli), "--no-cache", str(HERE / "normalize.mts")],
                            input=json.dumps(fields), text=True, encoding="utf-8", capture_output=True,
                            check=True, timeout=15, cwd=REPO)
    return json.loads(result.stdout)


def normalize_receipt(receipt):
    payload = []
    for item in receipt.items:
        payload.extend([{"kind": "quantity", "raw": item.cantidad_raw},
                        {"kind": "money", "raw": item.precio_unitario_raw},
                        {"kind": "money", "raw": item.importe_raw}])
    payload.extend([{"kind": "money", "raw": receipt.descuentos_raw}, {"kind": "money", "raw": receipt.total_raw}])
    values = normalize_batch(payload)
    return {"items": [{"descripcion": item.descripcion, "cantidad": values[3*i],
                       "precio_unitario": values[3*i+1], "importe": values[3*i+2], "line_ids": item.line_ids}
                      for i, item in enumerate(receipt.items)], "descuentos": values[-2], "total": values[-1]}


def evaluate(case, raw, normalized):
    failures = []
    if len(raw.items) != len(case["expected"]):
        failures.append("item_count")
    for key, expected in (("total", case["total"]), ("descuentos", case.get("discount"))):
        if not numeric_equal(normalized[key], expected):
            failures.append(key)
    for i, (item, expected) in enumerate(zip(raw.items, case["expected"])):
        description, quantity, price, amount = expected[:4]
        actual = normalized["items"][i]
        if item.descripcion != description:
            failures.append(f"item{i}.description")
        for name, gold in (("cantidad", quantity), ("precio_unitario", price), ("importe", amount)):
            if not numeric_equal(actual[name], gold):
                failures.append(f"item{i}.{name}")
        gold_lines = case.get("item_lines", [[f"L{j+1}"] for j in range(len(case["expected"]))])[i]
        if item.line_ids != gold_lines:
            failures.append(f"item{i}.association")
        text = " ".join(case["lines"][int(line[1:])-1] for line in gold_lines)
        for name in ("cantidad_raw", "precio_unitario_raw", "importe_raw"):
            value = getattr(item, name)
            # Fixture gold, not the model description, excludes package numbers.
            evidence = text.replace(description, "", 1) if name == "cantidad_raw" else text
            if not supported_literal(value, evidence):
                failures.append(f"item{i}.{name}.unsupported")
        for name, gold in (("cantidad_raw", quantity), ("precio_unitario_raw", price), ("importe_raw", amount)):
            if gold is None and getattr(item, name) is not None:
                failures.append(f"item{i}.{name}.must_be_null")
    for name, gold in (("total_raw", case["total"]), ("descuentos_raw", case.get("discount"))):
        value = getattr(raw, name)
        if gold is None and value is not None:
            failures.append(f"{name}.must_be_null")
        if not supported_literal(value, " ".join(case["lines"])):
            failures.append(f"{name}.unsupported")
    return {"passed": not failures, "failures": failures}


def source_hashes():
    local = {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
             for name in ("literal.py", "literal-prompt.txt", "normalize.mts", "run.py")}
    domain = {name: hashlib.sha256((REPO / name).read_bytes()).hexdigest() for name in (
        "packages/domain/src/normalize.ts", "packages/domain/src/decimal.ts", "packages/domain/src/countries/ar.ts")}
    return local | domain


def run(args):
    if args.freeze_only:
        args.output.mkdir(parents=True, exist_ok=False)
        freeze = {"source_sha256": source_hashes(), "schema_sha256": hashlib.sha256(json.dumps(LiteralReceipt.model_json_schema(), sort_keys=True).encode()).hexdigest()}
        (args.output / "freeze.json").write_text(json.dumps(freeze, indent=2), encoding="utf-8")
        print(json.dumps(freeze), flush=True)
        return 0
    if args.split == "heldout":
        frozen = json.loads(args.freeze.read_text(encoding="utf-8"))
        if frozen["source_sha256"] != source_hashes():
            raise RuntimeError("frozen_sources_changed")
        schema_hash = hashlib.sha256(json.dumps(LiteralReceipt.model_json_schema(), sort_keys=True).encode()).hexdigest()
        if frozen["schema_sha256"] != schema_hash:
            raise RuntimeError("frozen_schema_changed")
        cases = json.loads((HERE / "literal-heldout.json").read_text(encoding="utf-8"))
    else:
        cases = CASES
    with args.model.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != MODEL_HASH:
            raise RuntimeError("model_integrity")
    args.output.mkdir(parents=True, exist_ok=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [str(args.server), "-m", str(args.model), "--host", "127.0.0.1", "--port", str(port),
               "-ngl", "0", "-t", "2", "-tb", "2", "-c", "4096", "-np", "1", "--jinja", "--reasoning", "off"]
    rows, memory_samples = [], []
    started = time.perf_counter()
    prompt = (HERE / "literal-prompt.txt").read_text(encoding="utf-8") + "\nOutput JSON Schema:\n" + json.dumps(LiteralReceipt.model_json_schema())
    with (args.output / "server.log").open("wb") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError(f"server_exit:{process.returncode}")
                try:
                    with opener.open(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except Exception:
                    time.sleep(0.5)
            else:
                raise RuntimeError("server_start_timeout")
            load_seconds = time.perf_counter() - started
            client = instructor.from_openai(OpenAI(base_url=f"http://127.0.0.1:{port}/v1", api_key="local", max_retries=0,
                http_client=httpx2.Client(trust_env=False, follow_redirects=False, timeout=120)), mode=instructor.Mode.JSON_SCHEMA)
            for case in cases:
                tick = time.perf_counter()
                row = {"id": case["id"]}
                try:
                    data, completion = client.chat.completions.create_with_completion(model="local-qwen",
                        response_model=LiteralReceipt, max_retries=Retrying(stop=stop_after_attempt(1), reraise=True),
                        temperature=0, seed=0, max_tokens=1200,
                        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": json.dumps(
                            {"ocr_lines": [{"line_id": f"L{i+1}", "text": text} for i, text in enumerate(case["lines"])]}, ensure_ascii=False)}])
                    inference_seconds = time.perf_counter() - tick
                    row.update(schema_valid=True, raw=data.model_dump())
                    normalize_start = time.perf_counter()
                    normalized = normalize_receipt(data)
                    row.update(schema_valid=True, raw=data.model_dump(), normalized=normalized,
                        evaluation=evaluate(case, data, normalized), inference_seconds=round(inference_seconds, 3),
                        normalization_seconds=round(time.perf_counter()-normalize_start, 3),
                        finish_reason=completion.choices[0].finish_reason,
                        usage=completion.usage.model_dump() if completion.usage else None)
                except Exception as error:
                    row.setdefault("schema_valid", False)
                    row.update(error_type=type(error).__name__, error=str(error)[:1500])
                row["seconds"] = round(time.perf_counter()-tick, 3)
                memory_samples.append(psutil.Process(process.pid).memory_info().rss)
                rows.append(row)
                (args.output / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
                print(json.dumps({key: row.get(key) for key in ("id", "schema_valid", "seconds", "evaluation", "error_type")}), flush=True)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
    metadata = {"split": args.split, "source_sha256": source_hashes(), "model_sha256": MODEL_HASH,
        "schema_sha256": hashlib.sha256(json.dumps(LiteralReceipt.model_json_schema(), sort_keys=True).encode()).hexdigest(),
        "corpus_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "load_seconds": round(load_seconds, 3), "max_sampled_server_rss_bytes": max(memory_samples),
        "rss_note": "Samples after requests, not a peak measurement; excludes client/OCR/API/database/OS.",
        "threads": 2, "slots": 1, "context": 4096, "gpu_layers": 0, "attempts_per_case": 1,
        "normalization": "Existing domain normalizeAmount(argentina) and canonicalDecimal via installed offline tsx; no domain edits.",
        "heldout_status": "Fresh synthetic challenge set, not representative statistical validation." if args.split == "heldout" else "Known development cases; not independent evaluation."}
    (args.output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata), flush=True)
    return 0 if all(row.get("evaluation", {}).get("passed", False) for row in rows) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=("development", "heldout"), default="development")
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--freeze-only", action="store_true")
    args = parser.parse_args()
    if not args.freeze_only and (args.server is None or args.model is None):
        parser.error("--server and --model are required for inference")
    if not args.freeze_only and args.split == "heldout" and args.freeze is None:
        parser.error("--freeze is required for heldout inference")
    raise SystemExit(run(args))
