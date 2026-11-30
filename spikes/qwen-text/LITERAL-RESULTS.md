# Literal extraction plus deterministic normalization — 2026-11-19

**Result: the deterministic normalization works in controls, but this Qwen configuration still fails the extraction checks.** No production replacement or enrichment was implemented. There were no new model downloads or dependency changes.

## What changed

- Qwen returns only literal product descriptions, raw quantities/prices/amounts, supporting line IDs, a general discount and total. It has no enrichment fields.
- The model is instructed to copy printed numeric strings, without locale conversion, calculation or repair. Unknown numbers must be actual JSON null.
- A standalone offline TypeScript bridge calls the existing `normalizeAmount(raw, argentina)` and `canonicalDecimal` helpers. Their source and country configuration are unchanged. Raw observations remain stored separately from normalized strings/nulls.
- Output is checked against expected observations and product associations. A whole-token check rejects unsupported raw numbers, including zero appearing only as a digit inside another price. Evidence presence alone still does not prove a correct numeric role or association.

## Frozen evaluation procedure

The seven old cases were development data, not independent validation. The simplified prompt includes one separate worked example with `TE NEGRO` at `900,00`; expected fixture values are never supplied as model answers. There was one development run and no further prompt tuning after inspecting it.

After that run, [the freeze manifest](literal-freeze.json) pinned the prompt, schema, runner, shared experiment dependency and three domain helper/configuration files. The runner change between development and freeze only strengthened dependency-hash recording; it did not change the prompt, schema, inference settings or evaluator. The original development runner is retained outside Git alongside its run.

Only after the freeze were [seven new synthetic challenge cases](literal-heldout.json) created. The heldout command checked all source/schema hashes before reading those cases, used one attempt per case, and did not modify the frozen sources or prompt afterward. This is an unseen synthetic challenge set, **not a representative or statistically powered held-out receipt benchmark**. It was authored by the same parent agent and is not independent human ground truth.

## Observations

| Split | Complete, schema-validated responses | Complete fixture passes | Output-limit exceptions | Median request time | Request min–max |
| --- | --- | --- | --- | --- | --- |
| Known development cases | 3/7 | 0/7 | 4/7 | 58.505 s | 5.388–78.585 s |
| Fresh frozen-prompt cases | 2/7 | 0/7 | 5/7 | 51.605 s | 6.109–60.087 s |

Incomplete responses raised `IncompleteOutputException` at the configured 1200-output-token limit. Their partial JSON was not admitted as a schema-validated result or repaired. Both commands exited 1. No retries, restarts to obtain better answers, post-hoc item removal, or changes to expected answers were used.

Five of the seven fresh requests exceeded the proposed 50-second upper target even without OCR, upload or queue time. Request time includes the offline normalization process for complete outputs; model and normalization times are also recorded separately. These one-run measurements do not support percentile or capacity claims. Maximum **sampled** server RSS was 1,250,578,432 bytes in development and 1,414,934,528 bytes in the fresh split; these are post-request samples, not measured peaks or whole-pipeline memory.

All runs used the existing Qwen3.5-0.8B Q8_0 artifact, llama.cpp b12359, two generation/batch threads, one slot, 4096 context tokens, no reasoning and zero GPU layers on the approximately 16 GB Ryzen 5 4600G host. Two threads are not a two-vCPU quota. No 4/8 GB memory cap or concurrent-submission test was performed.

## Concrete failures and useful distinctions

1. **Real product rows can be extracted while the receipt still fails.** The fresh two-product case retained the correct first two product descriptions, quantities and prices, then added TOTAL rows and a nonexistent discount item. Its correct numbers did not make the complete item list correct.
2. **Unknowns were still invented.** In the development unreadable-price case, Qwen copied `900,00` from the worked-example value into missing prices and total. The observation is consistent with example contamination, not proof of its internal cause. Deterministic normalization correctly represented that fabricated number as `900.00`; it could not turn it into a true fact. Source and null checks rejected it.
3. **A line amount was reused as an unknown unit price.** In `fresh_partial_numbers`, the printed `2.340,00` line amount survived, but Qwen invented quantity `1` and reused that amount as unit price. A textual occurrence is insufficient evidence for the number's role.
4. **Formatting is now separate from extraction.** Printed `1.300,00` and `2.450,00` correctly became `1300.00` and `2450.00` through the unchanged domain helper. Literal raw strings remain available. No item price was altered to reconcile a total.

The fresh OCR-instruction challenge ended at the output limit. That is a failed completion, **not a passed injection-resistance test**; no successful resistance or new injection success is claimed for it. The genuine printed-zero case also failed to complete, so its model behavior cannot establish correct zero handling. Deterministic controls distinguish real printed zero from unsupported substitutions.

## Verification and limitations

- All 16 deterministic experiment controls passed: the previous eight and eight new controls for source tokens, nulls, domain normalization, raw-data preservation, forbidden enrichment and evaluator behavior.
- A meaningful RED/GREEN control demonstrated that naive substring matching incorrectly accepts `0` inside `3850,00`; the whole-token implementation rejects it.
- Existing domain helpers were exercised through the real offline Node/tsx process, not mocked or rewritten. A malformed grouped amount returns null; existing raw data is unchanged.
- [Published outputs and metadata](literal-results.json) retain all 14 result records, including typed completion failures. Existing earlier enrichment results remain unchanged in [results.json](results.json).
- No application-wide suite or new helper static typecheck was run; application sources/dependencies were unchanged. The new TypeScript bridge was exercised at runtime by the Python controls and model-output normalization. No source-mutating formatter was used.
- No real OCR/photos, production acceptance score, real corpus, GLM comparison, representative accuracy, hardware cap, concurrent burst or end-to-end SLA was tested.

**Independent verification passed for integrity and reporting, not model suitability.** A fresh system-temp copy passed all 16 controls using scratch copies of unchanged domain sources and the real offline Node/tsx process. The verifier matched all 14 published records to original outputs, re-normalized/re-scored complete responses, checked both corpus hashes, the freeze/schema/current source hashes, development runner snapshot and actual model bytes, and confirmed no domain changes against the baseline. The parent spot check also passed all 16 controls.

One inherited annotation ambiguity was identified: the old weighted case expects `BANANA` while its OCR description includes `BANANA KG`. That model response was incomplete, so resolving this description convention cannot change its failure. Similar description-format questions in the fresh partial-number case do not remove its invented quantity/unit-price and extra-item failures. The frozen gold and model results were not changed after evaluation.

The earlier native-review preflight was unavailable because of untracked selection. Follow-up assessment again returned high/unassessable for that declaration requirement; no review receipt or approval is claimed. Independent scratch was retained under system temp; no new deletion attempt was made after the earlier cleanup-policy refusal.

## Recommendation

Keep deterministic monetary normalization separate, but do not replace the current extractor with this configuration. The experiment does not demonstrate that splitting responsibilities alone makes Qwen0.8B reliable. Any next configuration/model comparison needs separate authorization, the same explicit expectations, bounded retries and fresh evaluation data if the prompt is tuned again.

**Risk: item 5 (isolated model-server and offline Node/tsx execution; no installation or production dependency changes).**
