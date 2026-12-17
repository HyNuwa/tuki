# Ticket pipeline rev. 2 — production worker migration (`RapidOCR ONNX + Tier 0`)

Objective: migrate the production ticket pipeline (`packages/domain`, standalone offline Python worker, `apps/api`) from ADR 0005 (`PaddleOCR 3.7.0 + GLM-OCR Q4_K_M on Ollama`) to [ADR 0007](../../docs/adr/0007-rapidocr-spatial-tier0-worker.md) and [ticket-pipeline.md](../specs/ticket-pipeline.md) revision 2 (`RapidOCR ONNX PP-OCRv6_small + deterministic spatial Tier 0` with zero-epsilon V4 acceptance gate and `<= 1.5 GB` peak worker RAM). Owner: Maximiliano. Delivery: incremental work-unit commits with RED/GREEN tests; staging VM deployment requires separate remote authorization.

## Specs

- S1. Normative architecture and ADR aligned: [ADR 0007](../../docs/adr/0007-rapidocr-spatial-tier0-worker.md), partial-supersession note on [ADR 0005](../../docs/adr/0005-automatic-ticket-pipeline.md), [ticket-pipeline.md](../specs/ticket-pipeline.md) rev. 2, and [odd/specs/README.md](../specs/README.md).
- S2. `packages/domain` rev. 2 gates (`ticket-pipeline.md` §5, §7, §8, §10, §12): default `tolerancia_total = "0.00"` in `AR 2.0.0`, `V4` exact reconciliation as a mandatory acceptance gate in `scoreTicket`, `V3` strictly diagnostic (package-level rounding never blocks acceptance), explicit Tier 0 blocking abstention gates (`no_es_compra`, `descuento_ambiguo`, `monto_huerfano`, `formato_moneda_ambiguo`, `total_duplicado`, `baja_confianza_numerica`, `secuencia_invalida`, `item_incompleto`, `reconciliacion_ambigua`, `geometria_extrema`), and updated `versions` metadata preserving existing `DatasetRecord` privacy invariants.
- S3. Production offline Python worker (`apps/ocr-worker/`): resident stdin/stdout JSON-line worker with `prepare` (E1/E2/E3: OpenCV sharpness/min-side/pHash, EXIF strip, `<= 4 MP` cap, homography `toOriginal`, QR decode) and `extract_and_parse` (E4/E5: SHA-256 verified ONNX `RapidOCR`, socket-blocked offline, bounded `90/180/270 deg` auto-rotation composed into `toOriginal`, deterministic Tier 0 spatial/Viterbi/atomic parser + Zone-1/3/4/5 metadata projector emitting strict `ticket.v1` + `tier0` envelope). Never modifies frozen `spikes/receipt-corpus` modules.
- S4. `apps/api` integration (`ticket-pipeline.md` §3, §4, §9): update `apps/api/src/ingestion/{bridge,pipeline,queue}.ts` (and additive metadata typing in `db/schema.ts`) to run E4+E5 through the single resident offline worker without Ollama, persisting E4 lines + raw E5 Tier 0 JSON envelope under the existing 30-day retention purge and PostgreSQL 16 integration tests.
- S5. Staging Fluence VM deployment (blocked on separate explicit remote authorization): Docker Compose retiring Ollama, running the `python:3.12-slim` worker with `--network=none --cpus=2 --memory=2g --read-only`, verifying real RAM/latency alongside PostgreSQL, API, and Caddy on synthetic tickets.

## Tasks

| ID | Specs | Edit surfaces | Status | Commit |
|---|---|---|---|---|
| T0 | S1 | `docs/adr/0007-rapidocr-spatial-tier0-worker.md`, `docs/adr/0005-automatic-ticket-pipeline.md`, `odd/specs/ticket-pipeline.md`, `odd/specs/README.md`, `odd/tasks/ticket-pipeline-v2.md` | complete (docs/spec unit) | pending commit |
| T1 | S2 | `packages/domain/src/{config,types,validate,score,pipeline,countries/ar}.ts`, `packages/domain/test/` | pending | — |
| T2 | S3 | `apps/ocr-worker/` (Dockerfile, pinned runtime, `prepare` + `extract_and_parse` worker, Tier 0 `ticket.v1` header/metadata projector, unit + offline integration tests) | pending | — |
| T3 | S4 | `apps/api/src/ingestion/{bridge,pipeline,queue}.ts`, `apps/api/src/db/schema.ts`, `apps/api/test/` (real PostgreSQL 16 Testcontainers) | pending | — |
| T4 | S5 | Staging Compose / Fluence VM deploy (requires separate remote authorization) | blocked (awaiting remote authorization) | — |

## Log

- L1 (2026-12-16): Owner authorized updating `odd/specs/ticket-pipeline.md` after Linux 2-vCPU / 4 GB offline container validation (`8873889`). T0 authored ADR 0007, updated ADR 0005 with partial-supersession note, updated `odd/specs/ticket-pipeline.md` to rev. 2, updated `odd/specs/README.md`, and created this task logbook. No production TypeScript/Python source files modified in this documentation unit; existing `packages/domain`, `apps/api`, `spikes/receipt-corpus`, and 101 reserved `test` rows remain untouched. Next executable unit: T1 (`packages/domain` rev. 2 hard V4/Tier 0 gates with TDD).
