# Receipt corpus lab

Offline experimental foundation for [corpus C1-C3/C9-C10](../../odd/specs/receipt-corpus.md)
and [execution task T1](../../odd/tasks/receipt-learning-lab.md). Not a trained model,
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
indexes and training are not implemented in T1. Their CLI names return invalid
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
