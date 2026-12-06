# Receipt learning lab: local synthetic data and manual cloud handoff

Owner: Maximiliano. Date: 2026-12-01. Status: authorized implementation target, not a generated corpus or successful GPU run.
Parent: [corpus C1-C10](receipt-corpus.md), [training M1-M8](receipt-model-training.md), [execution S7/T11-T14](../tasks/receipt-learning-lab.md).

## Outcome and scope

Prepare at least 1,000 eligible synthetic OCR-to-literal-JSON examples locally and
a reproducible portable package that the user can run on a Linux GPU host.
Synthetic purchase data are simulations, not observed market prices or purchases.
Keep current raw-string/null semantics and separate semantic enrichment.

No agent cloud access, provider/account/session selection, credentials, spending,
upload, paid teacher, new OCR engine, local model training, production promotion or
embedding acquisition. The user chooses and operates external compute separately.

## H1. Additive diverse generation and preservation

Leave legacy `generate.py`, `render.py`, `ocr.py`, `align.py`, `exports.py`,
`records.py`, `splits.py`, `workspace.py`, the old recipe and Qwen helpers unchanged.
Their hashes bind prior frozen exports. Add a new `generate-diverse` CLI command
and `ar_diverse_v1` recipe, with recorded new-code/recipe and legacy-render hashes.
Preserve old `generate --recipe ar_core` outputs, errors and limits.

Use exact canonical Decimal transactions and the existing renderer/role traces.
Expand explicitly synthetic vocabulary, abbreviations, package-size strings,
generic descriptions, quantities, prices, missing print fields and item counts.
Use supported layout families with preassigned train/dev/test ownership. Existing
multiline geometry is unsupported by the conservative aligner; do not count it as
a positive merely to claim diversity. Check clean-image field bounds.

Engineering defaults: 100 images per immutable batch, two variants per group,
at most 12 batches/1,200 candidates. A target counts eligible examples after real
OCR/alignment, not generated images. Keep all exclusions and report actual counts.

## H2. Real OCR, eligibility and bounded scale

Reuse existing sequential PP-OCRv6 execution, immutable observation cache, locks,
resource guards and conservative alignment. No trace-derived answer leakage.
Retain the 1 GiB host floor, 8 GiB job RSS ceiling, 180 seconds per image and
12 GiB free-disk prerequisite. One cumulative four-hour OCR window includes the
new recipe pilot and all following batches; smaller invocations do not reset it.
Forecast from the first 100 actual images before scale-up. Preserve completed
chunks and stop with `budget_limited` when the forecast or guard prevents progress.
Never weaken labels or silently retry to reach 1,000.

The conservative whole-target forecast is reported as an estimate, not an extra
wall-clock limit. Gate each next bounded batch with the same measured 25% timing
margin against the original remaining window; right-size the final batch within
20-100 even images. If no next batch fits, stop. This permits useful partial
progress without changing the cumulative four-hour deadline or any resource cap.

On 2026-12-06 the user explicitly requested continuation to 1,000 after the prior
resource stop. Record that attempt as stopped, not as a still-running window.
A separately audited continuation gets at most four hours from its new start,
with unchanged resource/label limits and the original lifetime 1,200-candidate
cap. Reuse validated observation chunks from the interrupted batch; do not
re-render completed generations, alter prior artifacts or repeat completed OCR.
Stop on the next actual resource failure instead of automatically retrying it.

Validate each batch with the existing full evidence chain. Aggregate only
synthetic rows with the reviewed extraction profile. Check global example/image
uniqueness and group/template/image ownership before exporting any portable row.
No development/test membership changes in response to model performance.

## H3. Portable synthetic-only artifact

Use a new outside-Git destination and explicit file allowlist. Include train/dev/test
conversational JSONL, unchanged schema/prompt identity, relative file inventory and
hashes, per-partition membership, coverage/exclusion counts, new recipe/code hashes,
public model identity and manual training code/config/instructions.

Do not copy local manifests wholesale: they contain absolute workspace locators.
Exclude images, raw OCR/audit trees, real/private rows, source titles, arbitrary
files, credentials, provider config, Windows environments/wheels and model weights.
Cloud rows contain only the authorized instruction, OCR input and assistant JSON.
A standalone validator checks the portable inventory, row contract, counts and
partition invariants without access to the original private workspace.

Reject changed code/data/schema/prompt, mixed/private sources, links, nested-Git
outputs, existing destinations and unknown files without altering prior artifacts.
Keep incomplete attempts distinct; never overwrite an earlier valid package.

## H4. Manual Linux GPU training package

Provide a provider-neutral user-run script with explicit prerequisites and pinned
public Qwen revision. The Windows CPU environment is not a cloud dependency lock.
Document target-specific CUDA/PyTorch installation as a user action; do not claim
GPU compatibility from local unit tests or imports. No silent CPU/QLoRA/cloud fallback.

Use the documented text-only loader, explicit vision/MTP omissions, trusted local
model files and no remote code. Verify model artifacts before initialization.
Keep assistant JSON plus correct termination supervised; ignore prompt and padding.
Normalize `BatchEncoding` through its public `input_ids`, prove full-sequence token
equivalence, and reject boundary crossings, empty targets and silent truncation.
Audit lengths for every row before declaring eligible training membership.

Cloud configuration is a separately identified experiment, not an unreported
replacement for the CPU configuration. Preserve bounded LoRA/preflight/update/save
and evaluation principles from M2-M7. A dry-run validates data/tokenization only;
actual model load, backward/update/reload and GPU resource fit remain `not_run`
until the user executes them. Save adapter-only artifacts outside the input package.

## H5. Checks, evidence and delivery

Test CLI/public seams first: determinism/diversity/bounds, prior commands and errors,
global leakage/dedup, synthetic-only projection, portable allowlists/relative paths,
hash tampering, immutable rejection, complete JSON/termination masks and padding.
Use synthetic fixtures and outside-Git scratch. Reuse existing Qwen controls and
unchanged legacy export validation. Run an opt-in renderer/font check explicitly.

Independently verify privacy and executable environment surfaces proportionately;
no fabricated GPU PASS. Report actual generated/OCR/eligible/partition counts,
exclusions, length buckets, incomplete coverage, resource and time stops. Publish
only safe source/docs/aggregate evidence under the agreed staging-to-main flow.

New authorized surfaces under `spikes/receipt-corpus/`:
`recipes/ar_diverse_v1.json`, `receipt_lab/generate_diverse.py`,
`receipt_lab/cloud_bundle.py`, `cloud/*.py`, `cloud/*.json`, `cloud/*.txt`,
`cloud/README.md`, `tests/test_generate_diverse.py`, `tests/test_cloud_bundle.py`,
`tests/test_cloud_training.py`, and small synthetic `tests/fixtures/cloud-*` files.
Existing `cli.py`, `tests/test_cli.py` and README are parent-owned shared surfaces.
