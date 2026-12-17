# Receipt corpus lab

Offline experimental lab for [corpus C1-C10](../../odd/specs/receipt-corpus.md)
and [execution tasks T1-T5](../../odd/tasks/receipt-learning-lab.md). Not a trained model,
source acquisition tool, privacy detector or production pipeline replacement.

## Run

Use the existing isolated Qwen Python environment, with `-B` to avoid source-tree
bytecode. No installation, `.env`, credential loading or model execution is needed.
The init/source commands use only the standard library. The typed-record API imports the unchanged
`LiteralReceipt` from `../qwen-text/literal.py`, which transitively imports the existing
Qwen dependencies. That environment's `requirements.lock.txt` remains authoritative;
no second lock, global install or Python dependency change is introduced in T1.

```powershell
$LabPython -B spikes/receipt-corpus/cli.py init --workspace C:\outside-git\receipt-lab-v1
$LabPython -B spikes/receipt-corpus/cli.py sources audit --workspace C:\outside-git\receipt-lab-v1 --registry spikes/receipt-corpus/sources.yaml
$LabPython -B -m unittest discover -s spikes/receipt-corpus/tests -t spikes/receipt-corpus -v
$LabPython -B -m unittest discover -s spikes/qwen-text -p 'test_*.py' -v
```

Choose your own existing outside-Git parent directory; the example is not a private
dataset locator. `init` requires a new absolute local path, not `..`, UNC/device paths,
alternate data streams, a Git directory/worktree or a linked/reparse ancestor.
It does not create missing parents. Git markers in ancestors include ordinary `.git`
directories and linked-worktree `.git` files. For ambiguous `HEAD`/`objects` names,
local Git validates the exact directory with `rev-parse --resolve-git-dir` before
treating it as bare storage; names alone are not evidence. That read-only probe has
a five-second timeout, no inherited Git overrides or user/system configuration,
and no network or credential operation. Missing/failed Git inspection returns
`git_inspection_unavailable` (exit 3) before writes. Ordinary paths without these
markers need no Git subprocess. No prior directory is reused or repaired.
Executable lookup uses executable files in absolute, non-current-directory PATH entries;
non-executable files are skipped in favor of later executable candidates. Object-store
search/read access is checked before accepting a negative Git classification.

An initialized workspace contains `workspace.json`; generated runs add an exact
`.runs-owner.json` marker and immutable `runs/<id>/` artifacts. Its policy records seed 42, 100
documents/50 MiB per source, 200 MiB per invocation, one local job, four elapsed
hours per declared run and 12 GiB free before later scale-up. These are policies,
not measured capacity. `workspace_id` is the manifest's content fingerprint, not
a globally unique purchase or machine identity.

Payloads are fully serialized before directory creation. A unique file is flushed
and published using an exclusive hard link on the same filesystem: a complete new
file, never a replacement of prior data. `.incomplete` remains if publication fails;
readers reject interrupted attempts and unexpected entries. Unsupported filesystems
fail closed. No power-loss durability or protection against a hostile concurrent
filesystem owner is claimed. The workspace must be operator-controlled.

## Sources

`sources.yaml` deliberately uses the **JSON subset of YAML 1.2**; arbitrary YAML is
not accepted. Ten named candidates remain visible, including unresolved sources.
No source is initially eligible. Unknown authoritative URLs, revisions and evidence
hashes are explicit `null`, never invented. License declarations refer to the prior
documentary research, not fresh acquisition verification or legal approval.

Audit is read-only, capped at 1 MiB/100 entries, with per-source blockers and safe
aggregate output. An invalid source does not hide its siblings. It rejects malformed
registries, duplicate IDs/keys, invalid budgets, credentials/query-bearing URLs and
obvious local/private endpoints. This is **not** a DNS/redirect/download security
implementation: those checks are mandatory in the later acquisition adapter.
`--network` currently returns `network_stage_unavailable` (exit 3), without network
or writes. No ambient credentials, proxies or authenticated sessions are consulted.

### Local annotation inspection (T2)

Two offline adapters map **source annotations**, not PP-OCRv6 output. Inspect a
small local bundle without downloading, writing rows or emitting training targets:

```powershell
$LabPython -B spikes/receipt-corpus/cli.py sources inspect --workspace C:\outside-git\receipt-lab-v1 --source cord-v2 --input spikes/receipt-corpus/tests/fixtures/cord-annotations.json --limit 10
$LabPython -B spikes/receipt-corpus/cli.py sources inspect --workspace C:\outside-git\receipt-lab-v1 --source synthetic-receipts-ocr --input spikes/receipt-corpus/tests/fixtures/synthetic-annotations.json
```

These two input files contain invented annotation subsets, not source receipts.
The bundle keys are `schema_version: source-annotations.v1`, `source_id`,
`source_revision` (declared SHA or null), `source_kind` (`fixture` or `external`),
`split`, and `records`. A declared SHA matching the documented schema is not proof
of acquisition provenance. Local inputs must remain immutable and operator-controlled.

| Adapter | Supported annotation subset | Deliberate limits |
| --- | --- | --- |
| CORD | `ground_truth` JSON string, `valid_line` words/categories/groups; item name/count/unit-price/amount and explicit receipt total/discount | Source transcription is not recorded OCR. Duplicate roles, missing groups, subgroup metadata and unsupported item/discount structures block structural readiness. No `gt_parse` fallback. |
| Synthetic | `fields` JSON string, `lines[].name/qty/unit_price/total`, receipt total | Values remain canonical candidates. Rendered `words`, `words_photo`, `full_text` and hidden `source_title` never become observed OCR or target context. |

Missing annotation and explicit source null both remain unannotated, never confidently
absent; source pointers distinguish presence. Canonical numeric lexemes retain zero
and precision without a float conversion. They are explicitly typed `json_number`
candidates, not printed raw tokens. No monetary normalization or inference occurs.
Source records are unchanged; ignored structures remain available in the original.

Inspection accepts at most 1 MiB and 100 provided records. `--limit` inspects a prefix
and reports both provided/inspected counts. Nonpositive limits are invalid arguments;
limits above 100 are budget errors. Invalid records are counted without hiding valid
siblings. Reports contain only aggregate state/reason counts, lineage hashes and
fixed metadata, never product/payment/person values. Inspection is read-only;
`--network` and flags belonging to another command are rejected before processing.

Official partitions remain `train/validation/test` for CORD and `train/eval` for
synthetic receipts. The synthetic row's held-out policy must match its declared
partition. Unverified source revisions are reported, not silently promoted.

The fixture audit exercises ten invented mappings per adapter: five structurally
supported records each, one invalid CORD record and two invalid synthetic records,
with all other blockers explicit. **Training-eligible records: zero.** The live
ten-sample mapping audit is still required before larger ingestion. Source approval,
recorded OCR, role alignment and reviewed privacy projection remain blocking gates.
Live acquisition and `ingest` are not implemented by this offline unit; an example
count limit alone would not establish revision pinning or a network byte cap.

Documentary evidence (checked 2026-11-30, no receipt/image acquisition):
- [CORD schema/categories](https://github.com/clovaai/cord/blob/327310ce58c1623255821d062b3a759ff3789e3c/README.md) and [CC-BY declaration](https://huggingface.co/datasets/naver-clova-ix/cord-v2/raw/7f0115a4b758a71d6473b8d085751692da2fef98/README.md).
- [Synthetic card and declared Apache-2.0 license](https://huggingface.co/datasets/albertobarnabo/synthetic-receipts-ocr/raw/ed46e02b9b1136f6b54847c1d4bce9e94d11e55c/README.md) and [author's field serialization](https://huggingface.co/datasets/albertobarnabo/synthetic-receipts-ocr/blob/ed46e02b9b1136f6b54847c1d4bce9e94d11e55c/generator/build.py).

The registry pins documentary revisions and README hashes, not downloaded corpus
hashes or legal approval. All ten sources remain pending. License conditions,
attribution/privacy and actual sample provenance must be closed separately.

## Typed records

`receipt_lab.records.make_example(content)` assigns a SHA-256 identity to the
canonical JSON content. `validate_example(value)` checks that identity and the OCR
lineage; both return the strict `LabExample` model or a safe `LabError`. The schema
is an audit envelope, **not** a training prompt or production `DatasetRecord`.

- OCR lines and literal target strings are preserved. No money normalization,
  abbreviation expansion, default quantity, brand, size or EAN inference occurs.
- Each target field has an exact character span with its matching role, or an
  explicit abstention. T1 supports one contiguous span per field; automatic
  multi-line alignment belongs to T4, not a silent text repair here.
- Overlapping cross-role spans, extra fields, missing line associations and
  changed OCR hashes are rejected. This checks supplied evidence consistency;
  it cannot independently prove that an annotator assigned the correct role.
- Missing annotation can be retained as unscored, never included as confident
  null. Printed `0,00` is distinct from missing. Assistant proposals cannot be gold.
- Payment-only controls use `task: document_kind`, `target: null` and no item
  evidence. They do not weaken `LiteralReceipt`'s minimum-one-item rule.
- Inclusion requires the appropriate explicitly reviewed privacy profile. This
  is a caller attestation, not automatic PII removal. T5 must implement and verify
  actual reviewed projections before export. Source registry eligibility is a
  separate gate; a valid envelope does not grant source rights.

## Synthetic generation through export (T3-T5)

Generation uses the existing OCR environment's Pillow and an explicitly selected
installed font. It records font hashes/provenance without copying font files.
Use `$OcrPython` only for `generate`, and `$LabPython` for the other commands:

```powershell
$OcrPython -B spikes/receipt-corpus/cli.py generate --workspace C:\outside-git\receipt-lab-v1 --recipe ar_core --count 100 --seed 42 --font C:\Windows\Fonts\consola.ttf
$LabPython -B spikes/receipt-corpus/cli.py split --workspace C:\outside-git\receipt-lab-v1 --run <generation-id>
$LabPython -B spikes/receipt-corpus/cli.py ocr --workspace C:\outside-git\receipt-lab-v1 --run <generation-id> --python <existing-ocr-python> --models-dir <existing-models> --cache-dir <existing-cache> --limit 8 --progress
$LabPython -B spikes/receipt-corpus/cli.py align --workspace C:\outside-git\receipt-lab-v1 --run <ocr-summary-id>
$LabPython -B spikes/receipt-corpus/cli.py export --workspace C:\outside-git\receipt-lab-v1 --run <alignment-id> --output C:\outside-git\receipt-export-v1
$LabPython -B spikes/receipt-corpus/cli.py validate --output C:\outside-git\receipt-export-v1
$LabPython -B spikes/receipt-corpus/cli.py report --workspace C:\outside-git\receipt-lab-v1 --run <run-id>
```

Replace angle-bracket placeholders; do not run them literally. `split --run`
freezes the generated plan, rather than using the earlier planned `--recipe`
selector. Run OCR with `--limit 100` only after the eight-family measurement.
It reuses complete chunks only when image and worker/controller/runtime pins match.
No automatic retry or lock recovery occurs. An interrupted `.incomplete` run or
an existing `.ocr-lock` needs operator inspection, never deletion as a repair.

Every OCR invocation verifies the selected model bytes with the existing worker's
`verify_models` before considering cached successes. The declared wall budget
includes that probe. Only successful observations are reusable; failures and partial
summaries remain immutable attempts, so a later manual invocation can finish them.
Synthetic product text must exactly match its rendered field to attest the whole
span; mismatches are excluded, never repaired. Reports enforce a fixed aggregate
field/value allowlist and omit identifiers instead of echoing arbitrary artifacts.

| Stage | Guarantees and deliberate limits |
| --- | --- |
| Generate | Even counts 20-100; exact Decimal accounting; 50 clean/altered purchase pairs at 100; eight families; preassigned 80/10/10 images, no family/pair crossing. Hidden truth is audit-only. |
| OCR | Existing pinned Python 3.12/raw PP-OCRv6 small worker, sequential processes; no downloads or dependency changes. Runtime/model errors and raw evidence stay outside Git. |
| Resource control | At most 180 seconds/image and four hours/run; sampled process-tree RSS ceiling 8 GiB and host-available floor 1 GiB. Windows venv launcher descendants are included. Samples are not a true peak or private-memory measurement. |
| Align | Geometry assigns roles before numeric matching. Exact observed substrings only; unchanged domain normalization is a rejection check, never a repair source. Missing/cropped values stay null, zero stays zero. Missing/multi-region products exclude the whole receipt, not individual purchased items. |
| Projection | Synthetic-only allowlist of product/accounting evidence plus known printed labels. Headers, identifiers and footer instructions are omitted. Unexpected adjacent text excludes the example. Not general PII detection or approval for real sources. |
| Export | Separate train/dev/test message-only JSONL, schema, alignment, sanitization, manifest and report; no truth, family/split metadata or provenance in model input. Empty evaluation partitions block export. |
| Validate | Read-only inventory, bytes/hashes, exact messages, strict targets, privacy spans, groups/families/image hashes, code/schema/prompt and transitive local source bindings. No rewrite or repair. |

The local executor currently requires Windows Job Objects. It creates the launcher
suspended, assigns it before execution, then waits for all job members. Closing the
job kills its members, including children whose launcher exited early; unsupported
hosts or failed native job inspection return `ocr_job_control_unavailable` (exit 3).
This is process-lifetime ownership, not a filesystem/network security sandbox.
The implementation follows Microsoft's [job object contract](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
and [suspended process assignment](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject).
Tiny deterministic lifetime tests stub the host-memory sensor, not OCR capacity;
the real OCR attempts never bypassed memory limits. The corrected Job Object
controller completed the 100-image local run below on 2026-12-01.

Exports are local, versioned evidence bundles, not self-authenticating attestations.
Validation needs their original outside-Git workspace and matching source code.
Relevant code or source-evidence changes require a new alignment/export version; historical bundles
remain untouched. Generic run manifests bind file bytes, not legal source rights.

### First synthetic corpus completed, 2026-12-01

The existing 100 images completed actual PP-OCRv6 without failure. No code,
dependency, model, resource limit or prior artifact was changed for this run.

| Evidence | Observed result |
| --- | --- |
| OCR | 100 successes, zero failures; 92 newly executed, eight validated cache hits |
| OCR duration/resources | 1,076.940 seconds; median fresh image 10.989 seconds; sampled job RSS maximum about 691 MiB; sampled host available minimum about 3.01 GiB |
| Alignment | 84 accepted receipts, 192 items; 12 multi-region descriptions and four payment-only controls excluded |
| Frozen export | 66 train / 8 dev / 10 test receipts; 156 / 16 / 20 items |
| Null fields | Eight item quantities and ten unit prices remain explicitly null |
| Partition checks | Zero known group, family or image-hash connections across partitions |
| Reproducibility | All eight export files match a second export byte-for-byte; read-only validation preserves all hashes |
| Preservation | All 335 pre-existing workspace files and all eight historical diagnostic-export files unchanged |

The generated plan has 50 purchase groups and eight families at 80/10/10 images.
The eligible subset has 42 groups and **seven** families; generation coverage is
not accepted-data coverage. No purchased item was silently dropped from an accepted
receipt. Excluded originals remain in the immutable audit, not fabricated positives.
The compatible recipe is not coverage of every fiscal/tax layout. This is a frozen
synthetic training-preparation corpus, not human-confirmed real purchases, a blind
benchmark, measured Qwen quality or a trained model. External acquisition, semantic
retrieval/embeddings and training remain separate pending tasks.

**Earlier diagnostic pilot, 2026-11-30:** 100 generated images/50 groups; eight real OCR
family representatives completed in 102.875 seconds (median 12.685 seconds).
Seven aligned receipts were eligible, one multi-region product was excluded;
the diagnostic export is 5/1/1, not a quality benchmark or 100 training examples.
That first run sampled only the Windows launcher, so its RSS number is invalid as
worker memory evidence. A regression now checks descendants. The later 100-image
attempt stopped after four completed chunks when host available memory fell to
1,019,072,512 bytes; measured process-tree RSS for the stopped image reached
412,258,304 bytes. The 1 GiB floor was retained. Those historical attempts did not
complete the full OCR/export; their records remain unchanged after the later
successful run. Fine-tuning, embeddings and production accuracy remain unclaimed.

`generate` is separately reproducibility-tested with the installed Pillow runtime
and font. Configure `RECEIPT_LAB_RENDER_PYTHON` and `RECEIPT_LAB_TEST_FONT` for that
opt-in test; otherwise it is explicitly skipped. Deterministic tests use invented
worker observations, never represent them as real OCR, and never load model weights.

Acquisition/`ingest`, semantic targets/indexes and training remain unimplemented.
Existing private receipts, production code and model weights are unchanged.

## Diverse local data and manual cloud handoff

The authorized direction is local synthetic preparation toward 1,000 **eligible**
OCR-to-JSON examples, followed by a portable package the user runs on external
compute. No agent cloud access, upload, GPU run or private-receipt transfer is
authorized. See [handoff scope](../../odd/specs/receipt-cloud-handoff.md).

`generate-diverse` adds `ar_diverse_v1` without changing the legacy `ar_core`
recipe or its frozen-export bindings. Each batch has 20-100 even images, two
variants per purchase group and a required batch index 0-11. Seed, new-code,
recipe, installed-font and unchanged-renderer hashes identify each new run.
Vocabulary includes 48 ordinary and six weighted descriptions, abbreviations,
generic products, package-size strings, missing prints and varied item counts.
Seven existing layouts are supported positives; multiline positives remain
unsupported rather than being relabeled to increase the count.

```powershell
$LabPython -B spikes/receipt-corpus/cli.py generate-diverse --workspace <outside-git-workspace> --batch-index 0 --count 100 --seed 42 --font <installed-font>
```

Existing `ocr`, `align`, `export` and `validate` commands consume these immutable
runs. One cumulative four-hour OCR budget includes the new pilot and scale-up,
with at most 1,200 candidates; individual invocations do not reset it. Generated
count is not eligible count. Portable aggregation and cloud scripts are separate
commands; the generator itself does not train or upload anything.

### Portable handoff (local preparation, GPU execution unverified)

```powershell
$LabPython -B spikes/receipt-corpus/cli.py cloud-data --exports <validated-export-1> <validated-export-2> --output <new-outside-git-data>
$LabPython -B spikes/receipt-corpus/cli.py cloud-pack --data <validated-portable-data> --output <new-outside-git-package>
```

Only validated synthetic OCR exports enter `cloud-data`. Global example/image
duplicates and group/layout leakage are refused. A distinct manifest carries
relative file hashes, original evidence-chain digests and recipe/code identities,
not private workspace locators. The flat allowlist excludes raw images, real
receipts, original local manifests, environments, wheels and weights. Literal
targets retain observed strings/nulls; semantic enrichment is not added to gold.
Inputs and previous outputs are immutable; incomplete attempts are never valid.

`cloud-pack` copies that validated data and explicitly selected scripts into a new
folder. See [manual GPU instructions](cloud/README-cloud.md). Only `check` performs
local tokenizer/data auditing. GPU preflight/training/evaluation require Linux,
one visible CUDA device and user-installed dependencies; no cloud execution or
transfer occurs during packaging. The pinned 4096-token cloud recipe is distinct
from the earlier CPU experiment. GPU compatibility and quality remain unmeasured;
the first script explicitly omits resume and normalized-numeric/full-slice metrics.

### Actual preparation outcome (2026-12-06)

The validated aggregate contains **1,000 receipts / 2,094 items**: 84 legacy and
916 new diverse examples, split **801 train / 98 dev / 101 test**, with 501
purchase groups, seven supported families and 47 distinct observed descriptions.
The diverse recipe produced 934 actual OCR-successful candidates; 16 payment-only
and two ambiguous-numeric examples are excluded without label repair. No duplicate
examples/images or cross-partition connections were found. These are simulations,
not measured real-receipt model accuracy or representative market purchases.

The prior 379-example attempt stopped at its host-memory guard. The explicitly
requested continuation reused its 90 completed OCR chunks without repeating them.
A transient disk-pressure stop was preserved; a separately audited recovery only
proceeded after a fresh 30-second resource check, without deleting files, reducing
guards or resetting the continuation deadline. The final even batch contained 34
images and reached exactly 1,000 eligible examples. The new cumulative window
closed at 6,190.117 seconds of its 14,400-second cap. Final batch export replay
matched all eight files; all prior artifacts remain unchanged.

Portable data/package v2 and their replay have identical complete inventories.
An ordinary standalone validator invocation leaves the package unchanged. The
ZIP is verified against its explicit file inventory; its adjacent `.sha256` file
provides the transfer checksum. Data, archive and manual scripts remain outside
Git; the previous 379-example v1 package is preserved. Actual tokenizer-length
auditing, Linux process-group integration, GPU preflight and training remain
unrun; the user must pass `check` and `preflight` before training.

## Spatial parser prototype and unlabeled pilot (2026-12-16)

Isolated additive challenger documented in [SPATIAL-PARSER-RESEARCH.md](SPATIAL-PARSER-RESEARCH.md).
No frozen `ar_core`/`ar_diverse_v1` modules, production contracts, or reserved 101-receipt test
rows were modified.

- `recipes/ar_unlabeled_v1.json` and `receipt_lab/unlabeled_gen.py`: eight label-free Argentine
  thermal layout families (`one_line_right`, `two_line_qty_first`, `two_line_desc_first`,
  `wrapped_desc`, `tabular_cols`, `promo_vat_tender`, `weighted_package`, `negative_control`),
  `train`/`dev` only, with inline VAT tags, Ley 27.743 `IVA Contenido`, package-level rounding,
  and clean/perturbed (rotation, sinusoidal curl, contrast/blur) variants capped at `<= 4 MP`.
- `receipt_lab/spatial_parser.py`: pure-stdlib Tier 0 deterministic parser (Stage A polygon deskew
  + local-slope row chaining + right-edge `u_max` column clustering; Stage B Argentine tokenizer +
  16-state monotonic Viterbi beam `K=5`; Stage C exact integer-atomic accounting and multi-gate
  abstention aligned with `EXTRACTOR-CONTRACT.md` revision 2).
- `receipt_lab/spatial_eval.py`: warm in-process `PP-OCRv6_small` evaluation harness reusing the
  existing pinned OCR worker unchanged outside Git.

| Pilot evaluation (2026-12-16, outside Git) | Observed result |
| --- | --- |
| Unlabeled synthetic pilot (32 images, 16 clean / 16 perturbed, warm `PP-OCRv6_small`) | 28/28 valid purchases accepted (`14/14` clean, `14/14` perturbed); 2/2 payment-only rejected; 2/2 missing-total abstained; 0 false-accepted monetary errors; `mean_item_f1 = 1.0` |
| Synthetic pilot latency and RAM | Tier 0 parser `2.49 ms` p50 (`4.70 ms` max); warm `PP-OCRv6_small` `4.36 s` p50 (`7.05 s` max); peak process RSS `717,484,032` bytes (~684 MiB) |
| Read-only local real OCR check (10 saved OCR outputs; 3 complete Argentine / 5 items) | Initial run: 0/10 false accepts, 10/10 `no_valid_sequence`. After 5 general TDD fixes (post-`TOTAL` footer, pack-volume masking + column discipline, brand `OFF!`, unpriced `BODY_NOISE`, comma-thousands/`S.A.`): 2/3 complete Argentine receipts accepted in `3.22-5.13 ms` (4/5 exact item amounts; 3/3 `1.000` descriptions on the 3-item receipt); 3rd abstained safely on an OCR decimal corruption; 0/10 false accepts across all 10 receipts |

This small real sample validates the deterministic Tier 0 direction and latency/RAM profile, not
production coverage. Expanding a consented real dev set (30-50 diverse Argentine receipts) remains
required before deciding whether Tier 1 (`CRF + LightGBM`) is needed.

### Warm OCR runtime comparison: PaddleOCR 3.7.0 vs RapidOCR 3.10.1 ONNX CPU (2026-12-16)

Both arms used identical `PP-OCRv6_small` detection/recognition architecture, `cpu_threads=2`,
line orientation classifier disabled, and `<= 4 MP` image cap, measured serially on the same host
against the same 32 `ar_unlabeled_v1` receipts plus a rendered 40-item thermal receipt (`97` OCR
regions). RapidOCR ran in an isolated outside-Git Python 3.12 venv (`rapidocr==3.10.1`,
`onnxruntime==1.32.0`, `enable_cpu_mem_arena=False`); the pinned PaddleOCR venv stayed unchanged.

| Metric (`PP-OCRv6_small`, 2 CPU threads) | PaddleOCR 3.7.0 (`enable_mkldnn=False`) | RapidOCR 3.10.1 (`onnxruntime 1.32.0`) |
| --- | ---: | ---: |
| 32 unlabeled receipts accepted / false accepts | `28/28` / `0` | `28/28` / `0` (`mean_item_f1 = 1.0`) |
| Warm OCR p50 (32 receipts; RapidOCR excl. 1st cold fetch) | `4.36 s` | `1.16 s` (`0.76 s` min, `1.69 s` p95, `1.70 s` max) |
| 40-item receipt (`97` regions, `40/40` exact items) | `14.95 s` (`13.05 ms` parser) | `3.60 s` (`16.46 ms` parser) |
| Working RSS after 40-item receipt | `366 MiB` (`383,578,112` B) | `137 MiB` (`143,421,440` B) |
| Peak RSS (32 receipts / 40-item receipt) | `684 MiB` / `808 MiB` | `325 MiB` / `363 MiB` |
| 100-iteration warm soak (32 receipts + 40-item rotation) | Not run | p50 `1.22 s`, p95 `2.40 s`, max `5.01 s`; working RSS `130.7 -> 136.2 MiB` (`+5.5 MiB` delta), peak `426 MiB`, `0` OOM |

Verified RapidOCR ONNX model files fetched into its isolated venv:
- `PP-OCRv6_det_small.onnx`: `9,929,594` bytes, SHA-256 `090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f`
- `PP-OCRv6_rec_small.onnx`: `21,234,383` bytes, SHA-256 `6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884`

### Offline-pinned RapidOCR adapter and real-photo parity check (2026-12-16)

`receipt_lab/rapidocr_adapter.py` packages `RapidOCREngine` for strict offline CPU operation:
- Verifies exact file sizes and SHA-256 hashes (`ONNX_MODEL_MANIFEST`) before session load (`verify_onnx_models`, `stage_verified_onnx_models`).
- Passes explicit local `Det.model_path` and `Rec.model_path` while blocking Python sockets (`python_network_offline`) during both initialization and inference, preventing runtime downloads.
- Applies EXIF orientation, strips EXIF/GPS into a fresh raster, enforces `<= 4 MP` pixel cap, and emits immutable `OCRDocument` records directly consumable by `parse_spatial_receipt`.

| Real-photo head-to-head check (10 local private photos, outside Git) | PaddleOCR 3.7.0 (`PP-OCRv6_small`) | Offline RapidOCR 3.10.1 ONNX (`PP-OCRv6_small`, 2 threads) |
| --- | ---: | ---: |
| Complete Argentine receipts accepted (out of 3 / 5 items) | `2/3` (`4/5` exact amounts; `3/3` `1.000` desc on 3-item receipt) | `2/3` (`4/5` exact amounts; `3/3` `1.000` desc on 3-item receipt — 100 % parity) |
| False-accepted monetary errors (across all 10 photos) | `0/10` | `0/10` |
| Real-photo OCR latency (p50 / max) | `7.21 s` warm 4-thread (T6b) / `15.35 s` saved cold 2-thread | `1.33 s` p50 / `1.78 s` max (warm 2-thread, zero network) |
| Tier 0 parser latency on real photos (p50 / max) | `3.22-5.13 ms` (3 complete AR) | `3.70 ms` p50 / `7.23 ms` max (all 10 photos) |
| Working / Peak RSS during 10 real photos | `882 MB-1.03 GB` (T6b) | `136 MiB` (`142.9 MB`) working / `346 MiB` (`362.6 MB`) peak |

Caveats: these measurements are Windows desktop CPU runs (10 local real photos, only 3 complete
Argentine receipts). Linux 2-vCPU / 4 GB VPS validation and an expanded 30-50 real Argentine dev
set remain required before replacing production `odd/specs/ticket-pipeline.md`.

### Auto-orientation and 21-real-photo multi-country evaluation (2026-12-16)

Following read-only testing on 21 diverse real receipt photos outside Git (Argentina, Mexico,
Spain including Catalan, and France; 10 overlapping hashes from the earlier local set plus 11 new
photos), two additive TDD improvements were made without weakening any safety or accounting gate:

1. **Bounded auto-orientation in `rapidocr_adapter.py`** (`auto_rotate=True`, `OCRDocument.rotation_applied_deg`):
   - Zero extra OCR calls on upright photos (`median(w/h) >= 0.70` and `mean_score >= 0.78`).
   - When initial OCR produces vertical boxes (`median(w/h) < 0.70`, `>= 4` regions), retries at
     `90 deg` and `270 deg` CW under `python_network_offline()` and selects the upright orientation
     maximizing `(mean_score, median_wh)`.
   - When upright-aspect boxes have low recognition confidence (`mean_score < 0.78`), runs a single
     `180 deg` retry and adopts it only if recognition improves by at least `+0.10`.
2. **Multi-country & real-POS Tier 0 hardening in `spatial_parser.py`**:
   - Strictly acyclic post-`TOTAL` state lattice (`POST_TAX_INFO`, `POST_INFO_DISC`) so post-tender
     VAT breakdown tables (`TOTAL: base quota`, `10% base quota`) and post-`TOTAL` offer summaries
     stay in Zone 4/5 while conflicting duplicate grand `TOTAL` lines still fail with `ambiguous_total`.
   - Negative right-aligned amounts override tender lexemes (wallet/bank promo discounts in Zone 2),
     header payment-method lines stay in `HEADER` before `COL_HEADER`, date+time metadata lines stay
     in `HEADER`, and header operation IDs no longer trigger false `ambiguous_money_format`.
   - Tabular 5-column rows strip inline VAT rate columns (`21,00`), Hasar/Epson 4-decimal and slash
     multipliers (`qty/unit`, `1,0000 (06) x unit`) preserve exact scale without truncation across
     numeric PLU lines, left-aligned unit-price echo sub-lines are allowed only when verified against
     the preceding item (stray amounts still trip `orphan_money_line`), zero-value promo labels are
     excluded per `EXTRACTOR-CONTRACT.md` while genuine zero-priced merchandise is retained, and
     explicit plural promo summaries after a gross `SUBTOTAL` repeating inline item discounts are
     classified `informational` on lexical+structural evidence without ever inspecting `TOTAL`.

| 21-real-photo offline RapidOCR + Tier 0 eval (outside Git) | Baseline (before fixes) | Hardened (after TDD) |
| --- | ---: | ---: |
| Accepted complete receipts (12 complete readable in set) | `3/12` (`3/21` total) | `12/12` (`12/21` total: 9 AR, 2 ES, 1 FR) |
| Verified exact item line totals in accepted receipts | `5/5` (across 3 receipts) | `35/35` (across 12 receipts; `0` false-accepted monetary errors) |
| Genuine non-acceptable receipts safely abstained | `9/9` (`0` false accepts) | `9/9` (`0` false accepts: 2 payment slips, 5 cropped/partial, 2 OCR-corrupted) |
| Sideways photos recovered automatically (`90/270 deg`) | `0/3` | `3/3` (all 3 accepted with 14/14 exact items) |
| Offline OCR latency (2 CPU threads, `<= 4 MP`) | `1.59 s` p50 / `3.44 s` max | `1.88 s` p50 upright (`4.13 s` max); `1.96 s` p50 overall (`8.82 s` max incl. 3 rotated retries) |
| Tier 0 deterministic parser latency | `4.22 ms` p50 / `11.06 ms` max | `5.16 ms` p50 / `9.80 ms` max |
| Process RAM (`enable_cpu_mem_arena=False`) | `141 MiB` working / `847 MiB` peak | `137.9 MiB` working / `861.7 MiB` peak (`0` OOM) |

Limitations: these 21 photos are a convenience Windows desktop evaluation set (no English receipt
was present in the folder; two accepted non-Argentine receipts still absorb one adjacent header
line into item 1's description while keeping exact item counts and amounts). Independent Linux
2-vCPU / 4 GB container verification and a larger consented Argentine dev set remain required before
promoting any changes to production `odd/specs/ticket-pipeline.md`.

### Linux 2-vCPU / 4 GB offline container validation (2026-12-16)

Reproducible container specification added in `docker/Dockerfile.rapidocr-cpu` (`python:3.12-slim`,
exact pinned `rapidocr==3.10.1`, `onnxruntime==1.32.0`, `pillow==13.0.0`, `opencv-python-headless==5.1.0.95`,
non-root user `worker`; `764 MB` unpacked / `205 MB` compressed) and aggregate-only runner
`docker/run_linux_bench.py`. Running flat inside `/app/receipt_lab` caught and fixed two Linux
packaging issues in `receipt_lab/spatial_eval.py`: safe `REPO` path resolution when packaged outside
the monorepo tree, and true Linux working RSS via `/proc/self/status` `VmRSS` instead of `ru_maxrss`.

Executed under strict VPS-equivalent isolation:
`--network=none --cpus=2 --memory=4g --memory-swap=4g --read-only --tmpfs /tmp:rw,size=128m`
(`Linux 6.6.87.2-x86_64 glibc 2.41`, cgroup v2 `cpu.max = 200000 100000`, `memory.max = 4096 MiB`,
zero swap, verified SHA-256 ONNX models and private photos mounted read-only outside Git):

| Linux 2-vCPU / 4 GB offline container check | Observed result |
| --- | ---: |
| Cold engine initialization (SHA-256 verify + ONNX session load) | `1.09 s`; `50.25 MiB` cgroup (`92.46 MiB` VmRSS) |
| Synthetic 40-item tall receipt (`94` regions) | `accepted`, `40/40` exact items, total exact; OCR `3.87 s`, parser `12.86 ms`; cgroup `176.30 MiB` current / `331.27 MiB` peak |
| 21 diverse real receipt photos (offline, read-only mount) | **`12/12` complete receipts accepted** (`35/35` exact items, 100 % parity with Windows), `0/21` false accepts, `9/9` non-acceptable abstained, `3/3` sideways auto-rotated; OCR `1.92 s` upright p50 (`2.04 s` overall p50, `10.84 s` max rotated 4 MP); parser `5.73 ms` p50 (`15.34 ms` max) |
| Real-photo container memory (cgroup v2 / `/proc/self/status`) | `160.92 MiB` working cgroup (`220.43 MiB` VmRSS) / **`903.30 MiB` peak cgroup** (`960.43 MiB` VmHWM) out of `4096 MiB` (`22.1 %`, zero swap, `0` OOM) |
| 50-iteration warm soak (17 real receipts + 40-item rotation) | `86.38 s` total (`1.60 s` OCR p50, `2.94 s` p95, `3.49 s` max); working cgroup `152.12 -> 179.24 MiB` (`VmRSS 211.27 -> 239.12 MiB`, `+27.86 MiB`); peak cgroup flat at **`903.30 MiB`**, `0` OOM |

This confirms the offline `RapidOCR ONNX + Tier 0` stack fits inside a 2-vCPU / 4 GB Linux VPS with
more than `3.1 GiB` memory headroom (and even fits a 2 GB container with `> 1 GiB` headroom) without
swap or network access. Expanding the consented Argentine real dev set and drafting the production
spec update in `odd/specs/ticket-pipeline.md` remain separate next decisions.

## Paired CPU schema experiment (2026-12-16)

Keep the literal baseline for now. The shorter prompt/schema reduced median
latency but lost 15 exact product lists on the same 98 synthetic dev receipts.
These are 49 purchase groups and 65 distinct OCR inputs, not 98 independent
purchases. No test inference, training, OCR rerun or production change.

| Dev metric | Literal | Items only |
| --- | ---: | ---: |
| Exact ordered four-field lists | 36/98 | 21/98 |
| Valid / truncated | 96 / 2 | 98 / 0 |
| Description / quantity matches out of 160 | 50 / 103 | 38 / 83 |
| Unit price / line amount matches out of 160 | 132 / 132 | 136 / 142 |
| Non-null instead of expected null, matched positions | 12 | 18 |
| Output tokens | 16,840 | 10,245 |
| Median request seconds, excluding OCR | 9.18 | 6.76 |

Both passed 19, literal alone 17, simple alone 2. Field comparisons use exact
strings/nulls at the same position; missing or truncated rows score no matches.
The null metric is not a count of all possible hallucinations. Full-schema
matches (7 vs 21) are not directly comparable. The two truncations came from
one repeated input: after six items the output began an unwanted TOTAL item.
This does not establish what happened in older runs without captured output.

From this directory, use the existing spike environment and loopback-only
llama.cpp b12359 server with Qwen3.5-0.8B Q8_0, CPU, two threads, one slot,
4096 context, reasoning off. Run:

```text
python -B -m cloud.paired --data <absolute-v2-data> --output <fresh-outside-git-path> --port <local-port>
```

The command pins the source manifest, projects all partitions in source order
and sends only dev OCR plus each system prompt through Instructor JSON Schema.
Order alternates per pair, temperature and seed zero, one attempt, 512 output
tokens per request. The server/model identity is the operator's responsibility.
Keep projection.json, splits, raw predictions.jsonl and report.json outside Git.
An incomplete marker means the run cannot be treated as finished. The projection
is experimental, not a replacement for the original training package.

## Training acquisition/install outcome (T7, 2026-12-01)

The authorized isolated environment now contains all 62 verified candidate
wheels and **all nine original model files**. Offline installation and `pip check`
passed. After the first transfer stopped at 30 minutes, the explicitly authorized
90-minute range-resume completed in 114.265 seconds. Full weights passed the
approved SHA-256; the old 595,329,024-byte partial remains immutable. No model
load, generation, optimization or adapter exists.

The first request rejected an official CDN missing from the operational exact-host
list. A HEAD-only diagnosis and [official HF documentation](https://huggingface.co/docs/hub/en/models-downloading)
verified `us.aws.cdn.hf.co`; a seven-case regression retained HTTPS and hostile-host
rejection. Only that host was added, with unchanged sources, revision and caps.

| Observed stage | Result |
| --- | --- |
| Eight nonweight model files | 22,973,815 bytes, fully verified |
| Original weight file | 1,746,942,600 bytes; full SHA-256 `04b1c301231dd422b8860db31311ab2721511346a32cb1e079c4c4e5f1fe4696` |
| Authorized range resume | HTTP 206; exact suffix 1,151,613,576 bytes; 114.265 seconds; original partial preserved |
| 62 package wheels | 204,759,373 bytes, fully verified |
| Separate small-file/package download | 46.188 seconds; no weight retry |
| Offline exact-wheel installation | Exit 0, 221.516 seconds |
| Dependency integrity | `pip check` exit 0 |
| Corrected offline imports | Torch, Transformers, PEFT, TRL, Accelerate and Datasets imported; CPU/version assertions passed |
| Tokenizer/mask audit | Independent diagnosis verifies two unpadded synthetic masks; original failed assertion compared `BatchEncoding` to a list, not token IDs; M3 incomplete |
| Actual training capability | M4 `not_run`; checkpoint complete, but observed RAM headroom remains below language weights alone |

The scrubbed Windows child initially failed Torch cache initialization through
`getpass.getuser()`/Unix `pwd`. An explicit owned `TORCHINDUCTOR_CACHE_DIR` resolved
that failure without ambient identity or package changes. The original later
tokenizer-probe assertion remains preserved; independent use of public `input_ids`
matched full rendered-sequence tokenization exactly. Its two unpadded fixtures
contain 60/72 tokens with 18/24 supervised tokens, complete JSON/termination
coverage and zero boundary crossings. Actual-corpus length eligibility and padded
collator masks remain untested. The secondary `multiprocess.resource_tracker`
shutdown warning is retained separately; the fresh diagnostic had empty stderr.
Successful imports and fixture masks do not establish training compatibility.
The corrected import child peaked at 528,691,200 RSS bytes with minimum host
availability 4,432,887,808 bytes, preserving the 3 GiB reserve. The fully verified
checkpoint header contains 320 language tensors/752,393,024 elements: float32
language weights alone need 3,009,572,096 bytes (about 2.803 GiB), excluding other
allocations and without duplicating the tied output head. After acquisition,
4,565,753,856 bytes were available; only 1,335,472,128 remain above the 3 GiB floor.
That is insufficient for language weights alone, so no model load was attempted.
Parent independently streamed all nine model hashes, checked the Safetensors
index/header inventory and full extent, and rehashed the unchanged original
partial. The complete nine-file payload totals 1,769,916,415 bytes. Prior data/environments and
failed attempts remain intact. The planned repository training CLI is still
unimplemented; private operational commands are not that public interface.
Independent acquisition/install verification and the parent's repeated offline
`pip check` passed. A verifier-only LFS-pointer hash mistake was corrected once;
it was not artifact corruption. New verifier scratch evidence was copied and
hash-checked into durable private storage; scratch cleanup was denied, without
an alternate deletion attempt. No full software suite was repeated for this
operational/documentation-only stage.

## Initial training acquisition audit (T7, 2026-12-01)

At the initial audit checkpoint, neither the training stack nor original
checkpoint was installed. This historical metadata/documentation audit was
**not** a successful CPU preflight or a tested dependency lock. No weight/tokenizer
payload, wheel, installation, computation or credential access occurred during
that audit; the subsequent authorized execution is reported above.

| Candidate / boundary | Verified evidence or pending gate |
| --- | --- |
| Original model | Public, ungated, Apache-2.0 `Qwen/Qwen3.5-0.8B`, post-trained Transformers format, revision `2fc06364715b967f1860aea9cf38778875588b17`; not `-Base` or serving GGUF |
| Model files | Nine text-loading files including weights, index, tokenizer/config/template and license; declared total 1,769,916,415 bytes (about 1.648 GiB); separate cap 4 GiB |
| Package plan | 62 released Windows CPython 3.12-compatible wheels; 111 active dependency edges checked; declared total 204,759,373 bytes (about 195.3 MiB); separate cap 512 MiB |
| Artifact sources | Pinned Hugging Face model repository; public PyPI/files.pythonhosted.org; official PyTorch CPU index and its download-r2.pytorch.org artifacts; no authentication needed for this plan |
| Candidate versions | Python 3.12, CPU Torch 2.10.0+cpu, Transformers 5.3.0, PEFT 0.18.1, TRL 0.29.0, Accelerate 1.12.0, Hub 1.4.1, Tokenizers 0.22.2, Safetensors 0.7.0 |
| Isolation | New outside-Git training environment/cache only; do not modify the OCR, original Qwen or global environments; no CUDA/fused-kernel/sdist fallback |
| Resource evidence | Snapshot: 19.13 GiB free disk, 3.59 GiB available RAM; installed footprint unknown. Recheck the 12 GiB disk prerequisite and preserve the training 3 GiB host floor/12 GiB child RSS ceiling |

The exact package allowlist/hash plan is retained privately; its metadata file
SHA-256 is `75892427b6b2f200217ed5d07dab045463e394d2d8a84c7fe26fc3a72f356ca6`.
Expected combined model/package transfer is about **1.839 GiB**. Caps provide
failure bounds, not permission to substitute packages or additional artifacts.
At that checkpoint, explicit approval was still required before fetching
payloads; the subsequent authorization and bounded outcomes are recorded above.

Released source provides `Qwen3_5ForCausalLM` with nested `Qwen3_5TextConfig` and
the language-prefix conversion. Vision/MTP omissions must be deliberate; missing
or newly initialized language weights block preflight. Pure-Torch delta/convolution
fallbacks are documentary candidates, not measured CPU backward support. The
pinned template supports `enable_thinking=False` but lacks generation markers, so
`assistant_only_loss` alone cannot prove correct masks. Real load, mask fixtures,
finite backward/update, frozen-base evidence and adapter reload remain mandatory.
The RAM snapshot leaves less headroom above the guard than even the float32 token
embedding needs; do not infer capacity or start a model load from that snapshot.

Training should reuse existing extraction helpers without changing their frozen
bytes merely to add new modules; otherwise the validated corpus bindings change.
Corpus privacy/rights, no uploads/cloud, and the separate embedding-access gate
remain unchanged.

Primary evidence: [pinned model metadata](https://huggingface.co/api/models/Qwen/Qwen3.5-0.8B/revision/2fc06364715b967f1860aea9cf38778875588b17?blobs=true),
[model card](https://huggingface.co/Qwen/Qwen3.5-0.8B/blob/2fc06364715b967f1860aea9cf38778875588b17/README.md),
[released text loader](https://github.com/huggingface/transformers/blob/v5.3.0/src/transformers/models/qwen3_5/modeling_qwen3_5.py),
[released conversion mapping](https://github.com/huggingface/transformers/blob/v5.3.0/src/transformers/conversion_mapping.py),
[Transformers metadata](https://pypi.org/pypi/transformers/5.3.0/json),
[PEFT metadata](https://pypi.org/pypi/peft/0.18.1/json),
[TRL metadata](https://pypi.org/pypi/trl/0.29.0/json),
[official CPU Torch index](https://download.pytorch.org/whl/cpu/torch/).
Version-sensitive evidence uses actual release tags: Context7 substituted 5.6.0
when queried for Transformers 5.3.0, so that substitution was not used as proof.

## Failure contract and checks

Errors are JSON on stderr with stable codes, no offending input/path/receipt text;
stdout is empty on rejected commands. An OCR summary with failed images is emitted
with exit 6, not represented as a successful empty receipt. Exit codes: 0 success,
2 invalid arguments, 3 access/prerequisite, 4 data/lineage/privacy, 5 budget,
6 upstream execution. Resource aborts preserve an attempt ledger, no positive row.
Explicit incompatible flags and abbreviations are rejected before side effects.

Tests use fictional strings and outside-Git temporary directories, including real
Windows junctions. Disk publication failure is injected only at the filesystem
boundary, not presented as a real disk-full/OCR/model run. Previous workspace bytes
must remain identical after every rejected command. Existing Qwen behavior and
historical results remain untouched. The T3-T5 rollback boundary is the new pipeline
modules/commands and run-tree extension, with their tests/docs and owner log entries.
Preserve private evidence even on rollback; do not delete or repair it. No production
state or pre-lab private corpus depends on this unpromoted experiment.
