# Implementation specs

`mvp-p0.md` is the normative parent; each milestone spec below implements part of it and never reopens its decisions. Gaps are marked [Pending] in the spec that meets them.

| Spec | Milestone | Owner | Depends on | Parallel with |
|---|---|---|---|---|
| [`m1-contracts-gate.md`](m1-contracts-gate.md) | 1 — contract viability gate (W1, W2) | Maximiliano | — | M2a, M2b |
| [`m2-domain-api-mode-a.md`](m2-domain-api-mode-a.md) | 2 — monorepo, domain, API, Mode A, frozen W3 formats | Alexxe | — | M1, M2b |
| [`m2-s3-extraction-spike.md`](m2-s3-extraction-spike.md) | 2 — spike S3 | Alexxe | — | M1, M2a |
| [`m3-ingestion.md`](m3-ingestion.md) | 3 — ingestion and extractor | Alexxe | M2a, M2b | M1 |
| [`m4-verifier-epochs-claims.md`](m4-verifier-epochs-claims.md) | 4 — verifiers, epochs, roots, claims | Maximiliano (contracts, verifier, relayer) · Alexxe (epoch build, PWA) | M1 exit, M3 | — |
| [`m5-aggregation-provenance-poc-mcp-demo.md`](m5-aggregation-provenance-poc-mcp-demo.md) | 5 — aggregation, provenance, PoC, MCP, demo client | Maximiliano (delivery, capture, PoC) · Alexxe (aggregation, MCP, demo) | M2a, M3, M4 | partly after M2a |
| [`m6-integral-validation.md`](m6-integral-validation.md) | 6 — INT-01, INT-02, final demo | Maximiliano (INT-02) · Alexxe (INT-01) | M1–M5 | — |
| [`ticket-pipeline.md`](ticket-pipeline.md) | 3 — ticket pipeline rev. 2 (offline RapidOCR ONNX PP-OCRv6 + deterministic spatial Tier 0, exact V4 gate + automatic score; [ADR 0007](../../docs/adr/0007-rapidocr-spatial-tier0-worker.md)) | Maximiliano | M3 | — |
| [`receipt-corpus.md`](receipt-corpus.md) | Isolated receipt-learning lab: source eligibility, synthetic data, OCR-grounded labels and exports | Maximiliano | Existing OCR worker and literal experiment; no production replacement | Semantic lexical baseline |
| [`receipt-model-training.md`](receipt-model-training.md) | Isolated Qwen adapter training, CPU feasibility and paired evaluation | Maximiliano | Receipt corpus and successful measured preflight | Semantic retrieval |
| [`receipt-semantic-retrieval.md`](receipt-semantic-retrieval.md) | Isolated level-2 alias/catalog retrieval; optional EmbeddingGemma | Maximiliano | Corpus contracts; embedding access only for its optional arm | Corpus/model preparation |
| [`receipt-cloud-handoff.md`](receipt-cloud-handoff.md) | Diverse local synthetic corpus and portable user-run cloud training package | Maximiliano | Existing corpus/OCR contracts; no agent cloud access | Semantic retrieval |

```text
M1 ─────────────┐
M2a ──┬─ M3 ── M4 ── M5 ── M6
M2b ──┘
```

Owners and the team workflow: [`docs/tareas/README.md`](../../docs/tareas/README.md). An implementing agent reads the parent's sections named in its spec header, then its spec, and writes only inside the spec's edit surfaces.
