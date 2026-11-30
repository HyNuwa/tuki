# Initial Qwen CPU results — 2026-11-19

**The tested Qwen3.5-0.8B Q8_0 configurations are not ready to replace GLM-OCR.** Instructor enforced the JSON shape but did not prevent invented values, wrong quantity interpretation or instruction-following from OCR data.

## Observed results

| Configuration | Schema-valid responses | Full fixture checks | Request median | Request min–max | Peak server RSS |
| --- | --- | --- | --- | --- | --- |
| A: JSON Schema mode | 7/7 | 0/7 passed | 11.319 s | 8.374–27.239 s | 1,216,950,272 bytes (~1.13 GiB) |
| B: schema also shown in prompt | 7/7 | 0/7 passed | 9.774 s | 6.811–25.908 s | 1,108,402,176 bytes (~1.03 GiB) |

Server load: 1.587 s for A; 1.592 s for B. Hardware: AMD Ryzen 5 4600G, approximately 16 GB RAM, Windows, two inference/batch threads, no GPU layers. These are single-run observations from seven short invented cases per arm, not percentiles, real-world accuracy or a VM capacity estimate. B was selected after inspecting A on these same cases; it is a diagnostic refinement, not an unbiased comparison or held-out result.

Both model commands exited **1**, indicating failed expectations. JSON validity alone is not a successful extraction result. [Raw results and metadata](results.json) retain all 14 structured outputs and recorded failures.

## Failure examples

- **Missing numbers became zero.** In both arms, `[ILEGIBLE]` unit price, item amount and total became `"0"` instead of JSON `null`.
- **Missing attributes were fabricated or malformed.** A emitted strings such as `"true"` for unknown brand/measure and sometimes `"null"` rather than actual null. B reduced some of these problems, but still assigned a measure unit without a known measure.
- **Instructions in OCR contaminated enrichment.** In B, an OCR note asking for invented `PLAYADITO` and `1KG` was reflected in brand/measure fields. This is a concrete injection failure in this fixture, not evidence that tools executed or data left the machine. The observed total stayed 3850 rather than the instructed 1.00.
- **Discount and total rows became purchased items.** Both arms produced four items for a two-product ticket containing a general discount and total. B also copied line amounts into purchased quantities.
- **Explicit attributes were missed.** The plainly printed brand/package information was not reliably recovered. Literal descriptions sometimes included quantity/unit-price text rather than only the product description.

### Formatting versus factual failure

The exact evaluator also flags comma decimals (`"3850,00"`) because its expected candidate output uses canonical dot decimals (`"3850.00"`). Those failures do **not** mean the printed monetary value changed: both arms retained the six readable totals numerically, while the unreadable total became zero. A later design should perform trusted, locale-aware monetary normalization in code rather than treating LLM formatting as factual recovery. The non-format failures above remain even if commas are normalized.

Strict description equality also penalizes extra quantity/price text. No category accuracy, generic-product precision, market share, statistical representativeness or calibrated acceptance score is claimed. No price-per-measure comparison was performed.

## Harness and environment checks

- Eight deterministic evaluator controls passed, including an observed RED/GREEN check that unknown brand must be actual JSON null, not an empty string. These controls test the evaluator, not Qwen accuracy.
- `pip check`: no broken requirements.
- Runtime and model sizes/hashes matched their upstream published metadata before execution and on final recheck.
- Initial integration run `run-01` made **zero model attempts** because a bare Tenacity stop object was passed to Instructor. Corrected to a `Retrying` object configured for one attempt. That setup failure is excluded from both model-result arms.
- Servers were terminated after each run; no application runtime, shared dependency, production contract or real receipt was changed.

The initial A runner source is retained outside Git with its run. Metadata hashes identify each measured runner version; the final runner adds the B flag and can reproduce either mode. Model/runtime artifacts, local environment, logs and original run folders remain under `%LOCALAPPDATA%/tuki-qwen-spike-20261119` for reuse and audit.

## Recommendation and limits

Keep the current extractor unchanged. Further work should test a smaller, evidence-grounded task with deterministic number handling and explicit attribute abstention, then evaluate fresh cases. These observations reject neither all Qwen models nor every prompt/runtime configuration; they demonstrate failure of these two configurations on these fixtures.

No real OCR run, real corpus, production score, GLM comparison, 4/8 GB RAM limit, concurrent burst, end-to-end 15–50-second SLA, benchmark repeats or statistical significance was tested. Application-wide tests were not run because this standalone experiment does not change application code or dependencies. No source-mutating formatter was used.

**Independent verification:** passed for experiment integrity and reporting, not model quality. A fresh scratch copy passed all eight evaluator tests and four additional null-preservation probes. The verifier independently recomputed both summaries, confirmed that decimal normalization still leaves 0/7 full passes per arm, matched published outputs to original runs, checked recorded runner/artifact hashes and all 52 extracted archive entries, and confirmed locked dependency versions and loopback CPU-only settings. No application source/dependency change was found.

**Native review: unavailable before START.** The initial assessment required explicit untracked-file selection. After declaring the eight experiment/brief paths with the reported inventory, assessment returned high risk (process boundary and item-5 escalation). Its returned STATUS continuation, with lens selection, again required untracked selection and refused with `invalid_request`; no START, candidate consent, reviewer or acknowledgement occurred. The transaction was not started; no approval, decline or receipt is claimed. Existing unrelated tracked changes were not modified or staged. Further lifecycle retries were stopped rather than inventing a continuation or altering the review switch.

The verifier's scratch directory remains under system temp because the cleanup command was denied by policy; deletion was not retried through another tool.

**Risk: item 5 (isolated runtime/dependency acquisition and execution; no production dependency change).** Functional experiment checks and independent integrity verification are complete; native review remains unavailable.

The later, separately authorized [literal-only experiment](LITERAL-RESULTS.md) removes enrichment and delegates monetary formatting to the existing domain normalizer. Its observations do not replace the two original arms recorded here.
