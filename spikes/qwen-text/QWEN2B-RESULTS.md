# Qwen3.5-2B comparison — 2026-11-20

**Qwen2B completed all 14 responses and improved the stored-case results, but still fails important extraction rules.** It passed 3/7 known development cases and 5/7 reused challenge cases under the unchanged strict evaluator. This is a candidate for further evaluation, not an adopted replacement or real-world accuracy estimate.

## Completed comparison

| Model / split | Complete, schema-validated responses | Full fixture passes | Output-limit failures | Median request | Request min–max |
| --- | --- | --- | --- | --- | --- |
| 0.8B Q8_0, development (historical) | 3/7 | 0/7 | 4/7 | 58.505 s | 5.388–78.585 s |
| 2B Q8_0, development | 7/7 | 3/7 | 0/7 | 13.053 s | 7.127–36.221 s |
| 0.8B Q8_0, challenge (historical) | 2/7 | 0/7 | 5/7 | 51.605 s | 6.109–60.087 s |
| 2B Q8_0, reused challenge | 7/7 | 5/7 | 0/7 | 22.990 s | 19.787–35.342 s |

Both 2B commands exited **1**, because neither split passed every fixture. All requests completed below 50 seconds in this run, but timings exclude OCR, upload, queue and downstream work. No pipeline SLA is established. Load time was 3.671 s for development and 2.136 s for challenge. Maximum **post-request sampled** server RSS was 2,285,002,752 and 2,284,912,640 bytes respectively (~2.13 GiB); these are not peaks or whole-system memory requirements. No 4/8 GB VM or CPU quota was tested.

The actual retry found sufficient available memory: 6,263,660,544 bytes before development and 6,399,995,904 before challenge. The earlier low-memory refusal below is retained as acquisition/preflight history, not a model failure. [All raw/normalized results and metadata](compare-2b-results.json) are preserved without answer edits. No 2B prompt tuning, repair retries or extra inference attempts were performed.

### Remaining failures

- Two development cases omitted printed package-size tokens (`1L`, `500G`) from descriptions. Their numeric observations were correct, but losing that text matters for later product identification. The strict description failures were not waived.
- In weighted goods, Qwen returned quantity `1` and treated `0,750` as a unit price instead of recovering the printed weight and per-kilogram price. The inherited `BANANA` versus `BANANA KG` description ambiguity is separate and cannot excuse these monetary-role errors.
- In unreadable-number cases, the model copied `[ILEGIBLE]` into raw fields instead of actual JSON null. Existing normalization converted those nonnumeric markers to null, so these particular failures are raw-contract violations, not invented numeric totals.
- In the reused partial-number challenge, the printed `2.340,00` line amount was also assigned to an unknown unit price. That is a material unsupported-role error even though the number occurs in the OCR. The quantity marker normalized to null, but the incorrect unit price survived normalization.

The generic product, general-discount and simple OCR-instruction development cases passed completely. The reused challenge passed thousands formatting, product associations, genuine printed zero, general discount and its multiline OCR-instruction fixture. Passing two specific adversarial examples is **not** a general prompt-injection guarantee. Brand/category enrichment was not tested.

## Prepared artifacts

- Official Ollama distribution `qwen3.5:2b-q8_0`, text-only GGUF, 2,012,012,448 bytes.
- SHA-256: `e8bf47d40c5ba68baf8f3e503ee36710da6e8641cb0a670a508cff5b3f0cfbf7`.
- [Manifest](https://registry.ollama.ai/v2/library/qwen3.5/manifests/2b-q8_0); [content-addressed blob](https://registry.ollama.ai/v2/library/qwen3.5/blobs/sha256:e8bf47d40c5ba68baf8f3e503ee36710da6e8641cb0a670a508cff5b3f0cfbf7).
- Existing llama.cpp b12359 CPU runtime and Python environment retained. No new runtime/dependencies, vision projector or draft model were installed.
- Model and acquisition manifest remain under `%LOCALAPPDATA%/tuki-qwen-spike-20261119`, outside Git. This is an official Ollama distribution, not a Qwen-authored quantization or evidence of Qwen endorsement.

The additive [comparison launcher](compare_2b.py) configures the unchanged literal runner only within its own process. Prompt, schema, cases, source checks, normalizer, one-attempt policy, two threads, one slot, 4096 context and 1200 output-token cap remain unchanged. Both model sizes use Q8_0. [The comparison freeze](compare-2b-freeze.json) also records the launcher and new model identity. The original 0.8B source and freeze remain unchanged.

These are **previously published cases reused for a model comparison**, not a new held-out evaluation. The launcher corrects the stored metadata label accordingly. Host load differs from the historical run, so elapsed-time differences would be observational, not an isolated causal measurement of parameter count.

## Checks and preflight history

- All 21 deterministic controls passed: the previous 16 and five comparison controls.
- Observed RED/GREEN: conflicting `--acquire --freeze-only` originally reached acquisition validation instead of being rejected as a CLI conflict. A mutually exclusive argument group now rejects them with exit 2 before acquisition.
- Model file length and full SHA-256 matched the public registry layer before use.
- Actual benchmark preflight observed **1,874,563,072 available RAM bytes** (~1.75 GiB), below the configured **4 GiB host safety margin**; exit 1 with `model_not_started`.
- That margin is a conservative local safety policy, **not a measured minimum model requirement** and not proof about a 4/8 GB VM. No applications were closed, swap settings changed, services launched or existing user processes terminated.
- The retry ran only after this guard passed. No swap setting, guard threshold, prompt, schema, evaluator or original runner was changed to force it through.
- All 21 controls passed again after inference. Independent verification passed as detailed below; the earlier native untracked-selection preflight limitation remains unresolved. No production source/dependency change, commit or publication occurred.

## Reproduce the completed comparison

The model and runtime are retained outside Git. Use new output directories and the recorded freeze; the completed original directories must not be overwritten:

```powershell
$root = Join-Path $env:LOCALAPPDATA 'tuki-qwen-spike-20261119'
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/compare_2b.py --root "$root" --output "$root/new-compare-2b-development"
& "$root/venv/Scripts/python.exe" -B spikes/qwen-text/compare_2b.py --root "$root" --split heldout --freeze spikes/qwen-text/compare-2b-freeze.json --output "$root/new-compare-2b-challenge"
```

The original refused attempt created neither a model server nor a benchmark output directory. The successful retry used those still-new original names. The launcher rechecks host headroom on each inference command. Do not lower that guard silently to force a result. Servers were terminated after each completed run. Current extraction remains unchanged.

## Recommendation and limits

Prefer 2B over the tested 0.8B configuration as the **next experimental candidate**, while retaining the existing extractor. Before adoption, define and test conservative treatment of unreadable raw markers and numeric roles, preserve complete product descriptions, and evaluate new annotated examples, especially weighted/partial receipts. Do not alter stored expectations or call an evaluation on these now-known cases fresh validation. No new experiment is launched by this recommendation.

The small synthetic sets are not representative accuracy, and host load was not controlled between historical and current model runs. No model speed per token, production acceptance score, real-data benchmark, GLM comparison, enrichment quality, concurrent burst, whole-pipeline RAM, end-to-end SLA or new static TypeScript check is claimed. The application's full suite was not rerun because its sources and dependencies remain unchanged; all 21 standalone controls exercise the real offline normalizer bridge.

## Independent verification

Passed for comparison integrity and reporting, **not production suitability**. A new system-temp copy passed all 21 controls through the real offline Node/tsx bridge. The verifier independently re-normalized/re-scored all 14 responses, matched published records and metadata to original runs, recomputed summaries, checked all source/schema/corpus/freeze hashes and actual 2B model bytes, and confirmed the original 0.8B sources/results and domain code are unchanged. No model server remained. The verifier's first audit driver assumed a `heldout` publication key; correcting that audit-only assumption to the actual `challenge` key allowed the rest of the checks to complete. No experiment source, expectation or output was changed.

The earlier low-memory refusal measurement is historical parent-observed evidence; it is not independently reconstructable from completed-run artifacts. The verifier confirmed the two successful runs' recorded available-memory values. Independent scratch remains under system temp after the earlier cleanup-policy refusal; no new deletion attempt was made.

Native review remains pending because its untracked-selection preflight is unresolved; no START, candidate consent, reviewer result or native approval is claimed for this comparison. This is separate from the completed functional and independent integrity checks.

**Risk: item 5 (pinned model acquisition and isolated experimental process configuration).**
