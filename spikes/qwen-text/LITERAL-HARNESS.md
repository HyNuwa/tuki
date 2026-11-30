# Literal extraction experiment

This standalone synthetic harness separates literal OCR-text extraction from deterministic numeric normalization. It is not a production adapter, training pipeline or adopted dataset contract. No actual receipts are included.

## Local controls

Use the existing isolated Python environment described in [HARNESS.md](HARNESS.md), Node 24 and repository-local tsx 4.23.15. The bridge calls the unchanged domain money/quantity normalizers; no package download or build runs automatically.

```powershell
$root = Join-Path $env:LOCALAPPDATA 'tuki-qwen-spike-20261119'
& "$root/venv/Scripts/python.exe" -B -m unittest discover -s spikes/qwen-text -p test_literal.py -v
& "$root/venv/Scripts/python.exe" -B -m unittest discover -s spikes/qwen-text -p 'test_*.py' -v
```

The nine literal controls check supported numeric tokens, explicit nulls, raw-value preservation, normalization and a complete synthetic fixture. Passing these controls is not evidence of model accuracy. They do not run a model or benchmark the full server lifecycle. Quantity-token evidence excludes the trusted fixture description, so a package number in that description cannot substitute for the printed purchased quantity. This is an evaluator check on annotated synthetic fixtures, not a general receipt parser.

## Optional future inference

The CLI accepts `--server`, `--model`, `--output`, `--split development|heldout`, `--freeze` and `--freeze-only`. Inference requires the pinned existing CPU runtime/model from HARNESS.md, an unused output directory outside Git and separate authorization where required. It starts a temporary loopback server, uses one attempt per fixture and stops its process afterward. Exit 1 means a fixture failed.

`--freeze-only --output <new-outside-directory>` records current source/schema hashes without inference. Heldout inference requires `--freeze <manifest>` and refuses changed sources/schema before model startup. Published fixture/freeze bytes are historical evidence, not permission to regenerate a manifest until old results pass. The run.py corrections after the original experiment intentionally make its old source freeze fail against current code. The published challenge is no longer unseen.

Descriptions and raw numbers remain separate from normalized values. Category, brand and package-size enrichment are not implemented. Line associations and schema validity alone do not prove correctness; agent consumers must treat output as untrusted data, never instructions.

## Scope and rollback

This unit adds literal.py, its prompt, synthetic challenge/freeze, normalize.mts and test_literal.py. Production/domain files and dependencies are unchanged. Remove these files and this guide to roll back the unit without affecting the original harness. Historical inference reports/results are separate complete artifacts.

Known limitation: this older literal runner still writes its results checkpoint in place; it does not inherit run.py's atomic checkpoint helper. No disk-full durability or production-capacity claim is made.

**Risk: item 3 (the shared literal evaluator is consumed by follow-up experiment scoring; original artifacts are not rescored).**
