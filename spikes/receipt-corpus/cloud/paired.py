"""Project the frozen synthetic v2 corpus and compare two schemas on dev only."""
import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

from pydantic import Field, ValidationError

from cloud.contract import LiteralReceipt, StrictModel
from cloud.validate_data import validate_data, PROMPT
from receipt_lab.workspace import checked_path

SOURCE = "58c9cf5d02ac527f08cfa60b424c20dac534f98925a7b48087b5dcada6e0107c"
FIELDS = {"descripcion": "descripcion", "cantidad": "cantidad_raw",
          "precio": "precio_unitario_raw", "importe": "importe_raw"}


class SimpleItem(StrictModel):
    descripcion: str
    cantidad: str | None
    precio: str | None
    importe: str | None


class SimpleReceipt(StrictModel):
    items: list[SimpleItem] = Field(min_length=1)


MODELS = {"literal": LiteralReceipt, "simple": SimpleReceipt}


def compact(receipt):
    return {"items": [{k: item[v] for k, v in FIELDS.items()} for item in receipt["items"]]}


def score(arm, gold, text, finish):
    result = dict(valid=False, exact=False, extra=0, invented=0, full=False,
                  correct=dict.fromkeys(FIELDS, 0))
    if finish != "stop":
        return result
    try:
        answer = MODELS[arm].model_validate_json(text, strict=True).model_dump()
    except ValidationError:
        return result
    expected = compact(gold)
    actual = compact(answer) if arm == "literal" else answer
    result.update(valid=True, exact=actual == expected,
                  full=answer == (gold if arm == "literal" else expected),
                  extra=max(0, len(actual["items"]) - len(expected["items"])))
    for row, ref in zip(actual["items"], expected["items"]):
        for key in FIELDS:
            result["correct"][key] += int(row[key] == ref[key])
            result["invented"] += int(ref[key] is None and row[key] is not None)
    return result


def dump(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)


def project(source, output):
    if hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest() != SOURCE:
        raise ValueError("unexpected_corpus")
    manifest, rows = validate_data(source)
    if manifest["counts"] != dict(train=801, dev=98, test=101):
        raise ValueError("unexpected_counts")
    schema = SimpleReceipt.model_json_schema()
    instruction = PROMPT.replace("Return only JSON", "Extract purchased items only; exclude totals and discounts. Return only JSON")
    system = {"role": "system", "content": instruction + json.dumps(schema, sort_keys=True)}
    output.mkdir()
    (output / ".incomplete").touch()
    members = json.loads((source / "membership.json").read_bytes())
    index = {"source": SOURCE, "counts": manifest["counts"], "schema": schema, "splits": {}}
    for split, records in rows.items():
        path = output / (split + ".jsonl")
        with path.open("xb") as stream:
            for row in records:
                _, user, target = row["messages"]
                answer = compact(json.loads(target["content"]))
                SimpleReceipt.model_validate(answer, strict=True)
                messages = [system, user, {"role": "assistant", "content": dump(answer)}]
                stream.write((dump({"messages": messages}) + "\n").encode())
        index["splits"][split] = {"ids": [m["example_id"] for m in members[split]],
                                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    (output / "projection.json").write_text(dump(index), encoding="utf-8")
    return rows["dev"], system


def summarize(rows):
    n = len(rows)
    items = sum(r["items"] for r in rows)
    times = sorted(r["seconds"] for r in rows)
    return dict(n=n, items=items, valid=sum(r["valid"] for r in rows),
                exact=sum(r["exact"] for r in rows), full=sum(r["full"] for r in rows),
                truncated=sum(r["finish"] == "length" for r in rows),
                extra=sum(r["extra"] for r in rows), invented=sum(r["invented"] for r in rows),
                fields={k: sum(r["correct"][k] for r in rows) for k in FIELDS},
                prompt_tokens=sum(r["prompt_tokens"] for r in rows),
                output_tokens=sum(r["tokens"] for r in rows),
                median_seconds=statistics.median(times), seconds=sum(times),
                over_50s=sum(t > 50 for t in times))


def compare(dev, system, output, port):
    import httpx2
    import instructor
    from openai import OpenAI
    from tenacity import Retrying, stop_after_attempt

    captured = []

    def capture(response):
        response.read()
        captured.append(response.json())

    data = {arm: [] for arm in MODELS}
    with httpx2.Client(trust_env=False, follow_redirects=False, timeout=120,
                      event_hooks={"response": [capture]}) as http:
        client = instructor.from_openai(OpenAI(base_url=f"http://127.0.0.1:{port}/v1",
            api_key="local", max_retries=0, http_client=http), mode=instructor.Mode.JSON_SCHEMA)
        with (output / "predictions.jsonl").open("x", encoding="utf-8") as log:
            for i, row in enumerate(dev):
                original, user, target = row["messages"]
                gold = json.loads(target["content"])
                for arm in (list(MODELS) if i % 2 == 0 else list(reversed(MODELS))):
                    captured.clear()
                    started = time.perf_counter()
                    error = None
                    try:
                        client.chat.completions.create_with_completion(
                            model="local-qwen", response_model=MODELS[arm],
                            max_retries=Retrying(stop=stop_after_attempt(1), reraise=True),
                            temperature=0, seed=0, max_tokens=512,
                            messages=[dict(original if arm == "literal" else system), dict(user)])
                    except Exception as exc:
                        error = type(exc).__name__
                    elapsed = time.perf_counter() - started
                    if len(captured) != 1 or "choices" not in captured[0]:
                        raise RuntimeError("transport_error:" + str(error))
                    choice = captured[0]["choices"][0]
                    usage = captured[0]["usage"]
                    body = choice["message"]["content"] or ""
                    finish = choice["finish_reason"]
                    result = dict(index=i, arm=arm, seconds=elapsed, finish=finish, error=error,
                                  items=len(gold["items"]), tokens=usage["completion_tokens"],
                                  prompt_tokens=usage["prompt_tokens"], text=body,
                                  **score(arm, gold, body, finish))
                    log.write(dump(result) + "\n")
                    log.flush()
                    data[arm].append(result)
                if (i + 1) % 10 == 0:
                    print(dump({"pairs": i + 1}), flush=True)
    return {arm: summarize(records) for arm, records in data.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--data", required=True, help="Absolute frozen v2 data directory.")
    parser.add_argument("--output", required=True, help="New local directory outside Git.")
    parser.add_argument("--port", type=int, required=True, help="Local Qwen llama-server port.")
    args = parser.parse_args()
    source, output = checked_path(args.data), checked_path(args.output)
    if output.is_relative_to(source) or not 1 <= args.port <= 65535:
        parser.error("Invalid output or local port")
    dev, system = project(source, output)
    report = compare(dev, system, output, args.port)
    (output / "report.json").write_text(dump(report), encoding="utf-8")
    (output / ".incomplete").unlink()
    print(dump(report))


if __name__ == "__main__":
    main()
