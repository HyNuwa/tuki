# Receipt learning lab: corpus and synthetic data

Owner: Maximiliano. Author: MaxiFG. Date: 2026-11-30.
Status: implementation specification; no source ingestion, generation or training is claimed complete.
Parent boundaries: [ticket pipeline, sections 1-3](ticket-pipeline.md), [concepts brief](../../concepts_brief.md), and [training research](../../spikes/qwen-text/TRAINING-SEMANTICS-RESEARCH.md).
Companions: [model training](receipt-model-training.md), [semantic retrieval](receipt-semantic-retrieval.md), [execution logbook](../tasks/receipt-learning-lab.md).

## Problem and outcome

Five prepared training examples can exercise tooling but cannot establish useful extraction quality. Simply joining public datasets would scale incompatible labels, locales and hidden information. Build a versioned corpus whose targets describe the OCR the model actually receives, then measure transfer on real receipts.

This is an isolated experiment. It does not replace GLM-OCR, modify the production score, introduce a new production ticket contract, or turn model predictions into verified purchases. The supplied captions teach a generic distillation workflow; their question-answer objective is not adopted as the receipt extraction objective.

## C1. Execution boundaries and starting defaults

- Implement under `spikes/receipt-corpus/`; production application/domain sources and the existing Qwen experiment remain read-only.
- Use a separate local workspace outside every Git worktree for raw sources, images, OCR, exports, indexes, predictions and checkpoints. Do not write private paths or row-level examples into public reports.
- Reuse the existing `LiteralReceipt` model from `spikes/qwen-text/literal.py`. Its nullable Spanish fields differ from production `ticket.v1`; never translate the missing-value contracts implicitly.
- Reuse the existing `normalize_receipt` bridge and domain `normalizeAmount`/`canonicalDecimal` helpers. Do not copy their monetary algorithms or change their behavior to accept a dataset.
- Start with deterministic generators and local source adapters. No paid teacher, external LLM labeling, private upload, cloud machine, model-license acceptance or production deployment is authorized by this spec.
- Defaults below are reversible engineering budgets, not measured capacity, statistical minima or promises of model quality.

| Default | Initial policy |
| --- | --- |
| Seed | `42`, recorded everywhere; override creates a new recipe identity |
| Synthetic scale | validate 100 examples, then 1,000, then target 10,000; each stage must pass C6-C9 |
| Public sampling | at most 100 documents per eligible source, 50 MiB per source and 200 MiB total per invocation |
| Network | off by default; explicit `--network` permits only eligible public source endpoints within the caps |
| Local jobs | one OCR/generation job at a time; do not run training and OCR concurrently |
| Corpus execution | measure the first 100 examples before scale-up; at most four elapsed hours per declared run, with resumable completed chunks |
| Storage | require 12 GiB free before scale-up; stop the affected write before its declared budget is exceeded |
| First training recipe | `ar_core`: generated Argentine observations and separately approved local pairs |
| Auxiliary recipe | foreign item-labeled data stays separately identifiable; compare an explicit mixed recipe on dev, never silently concatenate it |

Source/model acquisition and their different budgets must not share one unlimited download switch. A smaller available corpus remains reportable when a source is unavailable; do not fabricate its contribution.

Forecast remaining OCR wall time from the measured pilot before starting the next scale. Do not turn the 10,000-example recipe target into an unbounded multi-day job or silently loop around the four-hour cap. Keep completed validated chunks, report `budget_limited`, and continue independent fixture/adapter/lexical tasks. A larger run budget is a real operator decision, not a reason to repeat routine approvals.

## C2. Registry and source eligibility

Create `sources.yaml` containing all named candidates, including excluded or pending ones. Each entry records `source_id`, authoritative URL, immutable revision or retrieval hash/date, declared license and evidence URL/hash, locale, task role, field coverage, official split policy, allowed endpoints, sample/byte limits, privacy requirements, and `status`/`reason`.

Eligibility requires explicit evidence for the intended local use and fulfillment of source conditions. A dataset card's license declaration is evidence, not blanket approval of redistribution, commercial use, proof images or derived weights. Keep raw data and derived artifacts private; unresolved conditions disable that source only. Do not infer permission from a downloadable URL or an ambient authenticated session.

| Candidate | Initial role | Constraint to verify before use |
| --- | --- | --- |
| CORD v2 | item/group supervision adapter; auxiliary locale | Indonesian receipts; map menu fields, preserve official partitions; declared CC-BY-4.0 |
| Synthetic Receipts OCR | structured/rendered supervision and degradation reference | declared Apache-2.0; listed locales omit Argentina; exclude hidden `source_title` from literal targets |
| SROIE | OCR/header auxiliary task | do not invent complete item labels; verify dataset rights separately from its paper |
| WildReceipt | possible auxiliary item/KIE adapter | verify current labels, revision and license; otherwise `pending` |
| CORU / ReceiptSense | possible multilingual auxiliary task | verify the selected task and annotation completeness; otherwise `pending` |
| ReceiptQA | optional comprehension auxiliary task | QA is not automatic receipt-to-item JSON; no P0 extraction export without a compatible mapping |
| Open Prices | price observations/proof metadata | proof links do not establish full receipt gold; data/images have different stated licenses |
| SEPA | Argentine vocabulary/catalog candidate | verify current official access, fields, revision and usage conditions |
| Open Food Facts | catalog/alias candidates for the semantic task | not purchased quantities or transaction gold; preserve source-specific licensing/quality caveats |
| Existing private pilot | consent-attested diagnostic pairs only | preserve original approvals and groups; assistant review is not human confirmation |

Adapters must use fixed source-specific URLs, unauthenticated access where public, bounded streaming and checked content types. Reject private-network destinations, unexpected redirects, archive path traversal, symlink/reparse outputs, excessive expansion and whole-shard downloads over budget. Do not print signed URLs, credentials, receipt text or offending personal values in errors. No automatic login or acceptance of terms.

## C3. Lab example contract

The internal `LabExample` is not the product's `DatasetRecord`. It contains:

| Field | Contract |
| --- | --- |
| `schema_version`, `example_id` | versioned envelope and stable content identity |
| `source_id`, `source_revision`, `source_kind` | provenance; kind is `synthetic`, `external` or `private` |
| `task`, `coverage`, `locale` | extraction/semantic/negative task; complete versus explicitly scoped fragment; observed source locale |
| `group_id`, `template_family`, `split` | grouping decided before augmentation; never random per image |
| `input.ocr_lines` | ordered `{line_id,text}` records from the actual recorded OCR run |
| `target` | unchanged `LiteralReceipt` for eligible positive extraction examples |
| `evidence` | JSON field pointer, source line, exact character span, numeric/product role, alignment result and abstention reason |
| `label_origin`, `eligibility` | original author/source, assistant proposal versus human confirmation, included/excluded reason |
| `privacy_profile`, `lineage` | reviewed input projection and hashes of immutable upstream artifacts |

Private generator truth and render traces are audit sidecars, never prompt context. The model sees only the frozen instruction/schema and its allowed OCR input, not expected answers, source titles, split names, provenance labels or generator fields.

The target contains `items[].descripcion`, `cantidad_raw`, `precio_unitario_raw`, `importe_raw`, `line_ids`, `descuentos_raw`, and `total_raw`. Raw numeric strings are exact observed OCR substrings in the appropriate role. Money normalization is a separate output, not a replacement target.

`null` means a field is missing, unreadable or not safely recoverable from this input. Missing source annotation is a different condition: mark the example incomplete/unscored or exclude it; do not manufacture confident null labels. Keep unknown-brand/size products and their monetary observations. Do not introduce a default quantity of one, package size, brand, EAN or zero.

Payment-only documents are useful controls, but `LiteralReceipt` requires an item. Store them as a separate document-kind task with `target: null`; do not fabricate products or change the existing schema. Foreign examples are not mislabeled Argentine observations. Fragment tasks must contain every eligible item in the declared fragment, not pretend to cover the whole purchase.

## C4. External-source adapters

Each adapter has a checked-in synthetic fixture showing its upstream shape and expected mapping; no actual source receipt is committed. Original annotations remain immutable.

For each candidate field, distinguish `annotated_observed`, `known_absent`, `unreadable`, `unannotated`, and `ambiguous_role`. Imported structured prices must be reconciled to actual OCR text and source positions. Do not render a canonical decimal as though it were a printed raw token.

Review at least ten sampled mappings per first adapter, or all if fewer, before larger ingestion. Record field coverage, excluded reasons and observed discrepancies; this is an engineering audit, not a universal sufficient sample size. Any non-reviewed source remains in the registry rather than becoming synthetic human gold.

Open Prices, SEPA and catalog records must not generate claimed real purchases. They may inform separately attributed vocabulary or synthetic transactions only under their recorded usage policy. Generated price/date/store combinations are explicitly simulated observations, not market measurements.

## C5. Deterministic Argentine generation

Generate a canonical transaction first using exact decimal arithmetic; render it second. Never ask an LLM to invent financial gold. Preserve the canonical transaction, rendered text, field-role/character ranges, layout coordinates, font identity, seed and transformation trace outside Git.

The initial recipe covers at least eight template families: compact supermarket, multi-line descriptions, quantity-before-description, aligned price columns, weighted goods, mixed promotions, faded/cropped printing, and instruction-like/footer noise. Different seeds using the same layout are not different families. Use installed local fonts with recorded provenance; do not bundle system fonts or download new fonts implicitly.

Coverage facets include abbreviations such as `LCHE`, generic products without brand/size, explicit package sizes, count versus weight, real printed zero, absent quantity/unit price, thousands/decimal punctuation, negative adjustments, item-level net discounts, general discounts, duplicate summary lines, product/quantity numeric collisions, long receipts and non-product payment/tax/footer rows. Each declared facet needs positive and abstention/control fixtures, not merely a recipe label.

Canonical arithmetic distinguishes gross price, line adjustment, net line amount, receipt-level adjustment, tax and payment/change. Do not apply an item discount twice, proportionally allocate a general discount without evidence, force partial sums to the whole ticket total, or treat barcode/individual-weight sub-lines as extra products. Unsupported tax/adjustment layouts remain excluded from the first compatible task with a reason.

Use fictitious merchant/person identifiers; do not generate plausible real personal/tax/payment identifiers for committed fixtures. Catalog-derived product strings retain their separate provenance. Synthetic truth never establishes an actual purchase, market price or real brand share.

## C6. Render -> PP-OCRv6 -> observable target

Run the existing pinned OCR worker as a local subprocess through its documented interface. Record worker/model/runtime hashes and all transforms. Do not install another OCR engine, alter production code, overwrite old OCR, or silently switch model versions. Preserve the minimal environment needed by the worker, including `USERPROFILE` on Windows; do not leak unrelated credentials/proxy settings into it.

Build labels against the returned text, not ideal rendered text. Align OCR lines/tokens to the render trace using geometry, order and exact substring evidence. A numeric occurrence anywhere on a line is insufficient: its source role must match quantity, unit price, item amount, discount or total. Repeated equal numbers require a unique supported role; ambiguous correspondence abstains or excludes the example.

For every non-null field, retain exact observed text and its role evidence. Known generator values that disappeared or became uninterpretable in OCR must not leak into targets. Do not expand descriptions or repair encoding/spelling silently. If an encoding/transport defect is discovered, isolate it, preserve the old evidence, and rerun under a new version only after the defect is verified.

An entirely unreadable/product-free example is a rejection/document-kind control, not an invalid positive example forced into the item schema. An OCR failure is `upstream_failed`, not an invented empty receipt. Preserve failure counts and latency; bounded retries are recorded as additional attempts rather than hidden successes.

## C7. Grouping, splits and frozen evaluation

Deduplicate raw-file hashes, normalized source identities, decoded-image twins where available, and declared purchase groups. The existing two Coto encodings remain one group; a matching merchant alone never merges unrelated purchases.

Honor official source train/test boundaries. For generated data, assign template families and transaction groups before rendering/degradation. Clean/degraded twins, crops and alternate encodings stay together. Reject any duplicate/purchase/template connection that crosses a frozen boundary; do not move test data into training to repair the recipe.

`generate` creates its group plan before producing variants; later `split` validates/freezes those assignments instead of assigning augmented images independently. Missing merchant/purchase/template metadata is an explicit grouping limitation, not proof of independence; zero known group leakage is not a claim that every hidden duplicate was detected.

Use a seeded nominal 80/10/10 group allocation where source policy permits it, and publish actual counts rather than promising exact percentages for small group sets. Reserve unseen template families for a separate generalization slice. Real, synthetic and foreign-auxiliary results are always reported separately.

The seven local images and all inspected examples are diagnostic, not blind evaluation. Do not tune on their test responses or describe them as independent proof. A real-receipt promotion claim needs a newly authorized, independently labeled held-out cohort; its absence does not block corpus construction or experimental training.

## C8. Privacy projection and export

Before export, retain only reviewed product/accounting spans needed for the declared task. Omit customer/staff names, addresses, tax/payment/authorization identifiers and unnecessary codes. Source originals remain outside Git and unchanged. A corpus-specific allowlist is not general anonymization or legal approval.

Export separate `train.jsonl`, `dev.jsonl`, `test.jsonl`, `schema.json`, `alignment.json`, `sanitization.json`, `manifest.json` and `report.json`. Training rows are conversational input plus the exact assistant JSON target. Do not train from a combined audit file. One manifest binds all partitions, recipe/split policy, eligibility decisions, schema/prompt, source/model/OCR/code hashes and output byte hashes.

Byte reproducibility applies to deterministic generation and re-export from the same frozen OCR evidence under the same pinned environment. Wall-clock/RSS observations belong in separate run metadata and need not match. A fresh OCR run is a new recorded execution; do not promise identical timing/confidence bytes or rewrite the old run when it differs.

Create a new versioned output directory; never overwrite a successful corpus or a human review. Serialize fully to unique same-directory temporary files and atomically replace only files owned by the new run. Reject pre-existing output symlinks/reparse points, nested-Git destinations and unexpected files. A rejected command must leave prior files and hashes unchanged. Interrupted attempts have explicit incomplete state and are never accepted as a valid export.

## C9. CLI and stage outcomes

Planned entry: `$LabPython -B spikes/receipt-corpus/cli.py <command> --workspace <outside-dir>`. It runs from the repo root in an isolated environment; it never reads `.env` or arbitrary user Python modules. Commands below are planned interfaces, not tools already implemented.

| Command | Required result |
| --- | --- |
| `init` | new outside-Git workspace and declared limits; reject overwrite |
| `sources audit --registry <file> [--network]` | per-source eligibility/coverage; no silent downloads |
| `ingest --source <id> --limit <n> [--network]` | bounded immutable sample or explicit source blocker |
| `generate --recipe <id> --count <n> --seed <n>` | pre-variant group plan and deterministic transactions/render traces/images |
| `ocr --run <id>` | pinned worker outputs and attempt/resource ledger |
| `align --run <id>` | conservative targets and field-role evidence, no source edits |
| `split --recipe <id>` | validate/freeze preassigned groups before export; never rerandomize variants |
| `export --run <id> --output <new-dir>` | validated privacy-filtered JSONL bundle and manifest |
| `validate --output <dir>` | read-only full-bundle checks; never repairs or rewrites |
| `report --run <id>` | aggregate counts, exclusions, failures, timing and coverage |

Exit codes: `0` success, `2` invalid CLI/options, `3` permission/access prerequisite blocked, `4` invalid data/lineage/privacy, `5` resource budget exceeded, `6` upstream execution failed. Reject explicit options incompatible with a command before any acquisition/write; never silently ignore them. Structured error output contains stable codes and safe IDs, not offending receipt content.

Continue independent tasks after a component blocker. No broad retry loop, alternate credentials, paid fallback, test-answer edits or weaker validator. Completion of a stage requires observed outputs and passing applicable checks, not merely creation of a directory or a schema-valid response.

## C10. Edit surfaces, tests and completion

New public code/configuration surfaces, with tests and documentation in the same behavior unit:

| Paths under `spikes/receipt-corpus/` | Purpose |
| --- | --- |
| `README.md`, `cli.py`, `sources.yaml`, `recipes/*.json`, `requirements-corpus.lock.txt` | public entry, source/recipe declarations and isolated corpus dependencies |
| `receipt_lab/__init__.py`, `workspace.py`, `records.py`, `sources.py` | immutable workspace, typed envelopes and source policy |
| `receipt_lab/adapters/{__init__,cord,synthetic_receipts}.py` | source-specific mappings, not a universal label guesser |
| `receipt_lab/{generate,render,ocr,align,splits,exports,report}.py` | deterministic generation through audited export |
| `tests/{__init__,test_cli,test_records,test_sources,test_generate,test_ocr,test_exports}.py` | CLI/public-interface regression and invariant tests |
| `tests/fixtures/*.json`, `tests/fixtures/*.txt`, `tests/fixtures/*.png` | tiny visibly synthetic fixtures only |

Training/semantic files are enumerated by their companion specs. No other member folder, existing private corpus file, production source, existing schema/helper or root dependency lock is an allowed implementation edit surface. Tracking/aggregate docs may be updated in their existing owner paths.

For applicable behavior changes, observe RED -> GREEN through the public CLI. Required scenarios: identical seed/hash; cross-role same-number rejection; `LCHE` stays literal; package quantity is not purchase quantity; missing versus unannotated distinction; printed zero versus missing; item discount not subtracted twice; payment voucher rejection without invented item; exact source/official/grouped splits; hidden-title leakage rejection; extra export fields; private spans/identifiers; changed source/schema/corpus hash; invalid command combinations; resource cap; interrupted/partial write preservation; malicious archive/output link; and unchanged prior command behavior. Tests use outside-Git scratch and no real private data/network/model inference.

Proposed runner: `$LabPython -B -m unittest discover -s spikes/receipt-corpus/tests -t spikes/receipt-corpus -v`, plus the unchanged 29-control Qwen suite. Separate opt-in OCR integration from deterministic fixtures. Report a missing runtime as unavailable, never as a mocked integration PASS. Check-only validation must preserve every input/output hash.

Corpus completion requires a reproducible eligible export, coverage/exclusion report, zero known train/test group leakage, explicit source-rights/privacy status, all applicable deterministic checks and a recorded OCR integration result. Quantity alone is not a quality gate. If only fixtures are available, call the result a fixture corpus; never claim all named sources were ingested or a production corpus was validated.

## Alternatives and references

One mixed download/export was not selected because source labels and rights differ. Teacher-only generation was not selected because it adds cost and unverified financial labels; deterministic truth plus actual OCR is the initial path. A production API/database/vector-store rewrite is unnecessary for this offline lab. These are scoped implementation defaults, not rejection of later measured alternatives.

- [CORD source and labels](https://github.com/clovaai/cord).
- [Synthetic Receipts OCR schema, locales and source titles](https://huggingface.co/datasets/albertobarnabo/synthetic-receipts-ocr/raw/main/README.md).
- [Organizer-authored SROIE report](https://arxiv.org/html/2103.10213v1).
- [Open Prices data card](https://huggingface.co/datasets/openfoodfacts/open-prices/raw/main/README.md).
- [SEPA official source](https://www.argentina.gob.ar/economia/industria-y-comercio/defensadelconsumidor/precios-sepa).
- [Open Food Facts documentation and license distinctions](https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/).

Sources were checked as documentation, not downloaded datasets or legal approval. Recheck revisions/conditions at acquisition and freeze them before use.
