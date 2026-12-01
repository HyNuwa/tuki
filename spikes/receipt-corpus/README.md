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
