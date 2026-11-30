# Receipt corpus lab

Offline experimental foundation for [corpus C1-C3/C9-C10](../../odd/specs/receipt-corpus.md)
and [execution tasks T1-T2](../../odd/tasks/receipt-learning-lab.md). Not a trained model,
source acquisition tool, privacy detector or production pipeline replacement.

## Run

Use the existing isolated Qwen Python environment, with `-B` to avoid source-tree
bytecode. No installation, `.env`, credential loading or model execution is needed.
The CLI uses only the standard library. The typed-record API imports the unchanged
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

The workspace contains only `workspace.json`. Its policy records seed 42, 100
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

Semantic targets, training prompt projection, acquisition, generation, OCR, exports,
indexes and training remain unimplemented. Their CLI names return invalid
arguments rather than pretending to complete. Generator truth/provenance must never
be sent as model input; no prompt builder exists yet.

## Failure contract and checks

Errors are JSON on stderr with stable codes, no offending input/path/receipt text;
stdout is empty on failure. Exit codes: 0 success, 2 invalid arguments, 3 access or
prerequisite, 4 data/lineage/privacy, 5 budget, 6 upstream execution (reserved).
Explicit incompatible flags and abbreviations are rejected before side effects.

Tests use fictional strings and outside-Git temporary directories, including real
Windows junctions. Disk publication failure is injected only at the filesystem
boundary, not presented as a real disk-full/OCR/model run. Previous workspace bytes
must remain identical after every rejected command. Existing Qwen behavior and
historical results remain untouched. Rollback boundary: this directory and its T1
owner/logbook entries only; no existing corpus, model or production state depends
on this unpromoted experiment.
