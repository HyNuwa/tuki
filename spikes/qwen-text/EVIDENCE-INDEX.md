# Reading the preserved Qwen evidence

These reports are historical synthetic experiments, not production approval or a trained model. Publication preserves their complete original bytes and source attribution; later harness corrections do not silently rescore earlier outputs.

## Evidence and current instructions

| Historical observation | Complete artifact | Current harness guide |
| --- | --- | --- |
| Initial 0.8B: 0/7 strict passes in each arm | [Report](RESULTS.md), [14 records](results.json) | [Base harness](HARNESS.md) |
| Literal 0.8B: 0/7 strict passes in each split; 3/7 and 2/7 complete responses | [Report](LITERAL-RESULTS.md), [14 records](literal-results.json) | [Literal harness](LITERAL-HARNESS.md) |
| 2B: 3/7 development and 5/7 reused-challenge strict passes; 14 complete responses | [Report](QWEN2B-RESULTS.md), [14 records](compare-2b-results.json) | [Comparison harness](COMPARISON-HARNESS.md) |

Use the current guides for commands and controls. The original README/reports retain the counts, source revisions and review availability from their experiment dates. Current deterministic controls total 29 after the publication corrections; passing controls is not a model-accuracy result. No inference was repeated for publication.

The corrected base harness separates format/value diagnostics and preserves its prior checkpoint on write failure. The literal evaluator excludes the fixture product description from quantity evidence. The comparison CLI rejects experiment-only options in acquisition mode. Historical freeze files deliberately retain the older source hashes and therefore refuse changed current sources; do not overwrite them merely to make a command run.

## Important limits

Literal/comparison checkpoints still have the documented in-place-write limitation. Their source/schema freeze does not itself bind the challenge corpus; recorded result metadata identifies the corpus that actually ran. The comparison wrapper is a standalone CLI, not a hardened installer or a reusable in-process configuration context. Its host-memory guard is not a measured model minimum. Native review approvals cover scoped experimental code, not production suitability or all possible failure modes.

The [training/semantics research](TRAINING-SEMANTICS-RESEARCH.md) remains research, not implementation. The [private pilot status](PRIVATE-PILOT-STATUS.md) publishes aggregates only: no actual receipt images, OCR, annotations, dataset rows or model weights are included. No fine-tuning, embedding integration, production replacement, VM-capacity proof or end-to-end latency guarantee is claimed.

**Risk: none (passive evidence index; no execution or production contract change).**
