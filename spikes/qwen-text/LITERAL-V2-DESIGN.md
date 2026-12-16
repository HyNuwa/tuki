# Simplified Literal Schema v2 — Diagnostic Design

**Status:** software implemented and unit-tested (offline); live Qwen3.5-0.8B inference on v2 is **not run yet**.

## Why additive v2 instead of editing v1

`LiteralReceipt` v1 in `spikes/qwen-text/literal.py` and `spikes/receipt-corpus/cloud/contract.py` is hash-pinned (`schema_sha256`) across frozen benchmark evidence (`literal-freeze.json`), export validation (`exports.py`), and the 1,000-example synthetic dataset (`receipt-cloud-20261206-data-v2`). Editing v1 in place would break validation of existing artifacts.

## What changed in v2

| Field | v1 (`LiteralReceipt`) | v2 (`SimplifiedLiteralReceipt`) |
| --- | --- | --- |
| `items[].descripcion` | LLM | LLM |
| `items[].cantidad_raw` | LLM | LLM |
| `items[].precio_unitario_raw` | LLM | LLM |
| `items[].importe_raw` | LLM | LLM |
| `items[].line_ids` | LLM | Reconstructed deterministically (`deterministic_v2.py`) |
| `descuentos_raw` | LLM | Extracted deterministically from OCR lines |
| `total_raw` | LLM | Extracted deterministically from OCR lines |

Additional diagnostic controls in `run_v2.py`:

- **No numeric worked example in prompt** (`literal-v2-prompt.txt`), removing the `900,00` contamination source seen in v1 `unreadable_amount`.
- **Non-item row filter** strips hallucinated `TOTAL` / `DESCUENTO` entries from `items[]` and records dropped rows in `diagnostics`.
- **Direct OpenAI JSON-schema call with `repeat_penalty`** (default `1.15`) and **raw partial-output capture** when `finish_reason == "length"`, so repetition loops at `max_tokens` are recorded instead of discarded.
- **Apples-to-apples scoring:** `assemble_literal_receipt` rebuilds a full v1 `LiteralReceipt` so existing `normalize_receipt` and `evaluate` score v2 on the exact same rules.

## Run locally (when ready for live inference)

```powershell
$root = Join-Path $env:LOCALAPPDATA 'tuki-qwen-spike-20261119'
& "$root\venv\Scripts\python.exe" -B spikes/qwen-text/run_v2.py `
  --server "$root\llama\llama-server.exe" `
  --model "$root\model\Qwen3.5-0.8B-Q8_0.gguf" `
  --split heldout `
  --repeat-penalty 1.15 `
  --output "$root\diag-v2-heldout"
```
