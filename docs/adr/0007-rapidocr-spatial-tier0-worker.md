# ADR 0007 — Production ticket worker: offline RapidOCR ONNX + deterministic spatial Tier 0

**Status:** accepted by owner on 2026-12-16 after real-photo and Linux 2-vCPU / 4 GB container verification; production code migration (`packages/domain`, Python worker, `apps/api`) follows in incremental work units.
**Normative specification:** [ticket-pipeline.md](../../odd/specs/ticket-pipeline.md) (revision 2).
**Supersedes in part:** [ADR 0005 — Automatic ticket pipeline](0005-automatic-ticket-pipeline.md), specifically the E4 PaddleOCR runtime, E5 Ollama/GLM-OCR extraction runtime, non-zero V4 total tolerance, and 3 GB worker RAM budget. Ticket states, automatic end-to-end flow (no human review), privacy controls, HMAC `comercio_id`, 30-day retention, Postgres `jobs` queue, and country-module isolation remain unchanged.

## Context

Measured evidence from both the staging Fluence VM (2026-11-18) and isolated lab benchmarks (2026-12-16) invalidated the ADR 0005 runtime pair (`PaddleOCR 3.7.0` + `GLM-OCR Q4_K_M` via Ollama) for Tuki's 4 GB CPU-only VPS target:

1. **VPS RAM exhaustion (`odd/tasks/m3-contributor-app.md` L25):** On the 3-vCPU / 3,618 MiB Ubuntu 24.04 Fluence VM (`~3.1 GiB` idle), `GLM-OCR Q4_K_M` on Ollama alone peaked at `2,528 MiB` RSS and dropped `MemAvailable` to `660 MiB` (`17.7-31.7 s` latency), leaving insufficient headroom for PostgreSQL, API, Caddy, and a `~0.9-1.0 GiB` PaddleOCR process without fragile start/stop juggling.
2. **Real extraction accuracy (`odd/tasks/m3-contributor-app.md` L15-L18):** Even with schema-forced decoding, `GLM-OCR` achieved `0/5` to `2/5` description+amount pairs on real private Argentine receipts (with 1 wrong anchored amount) and degraded on long item lists.
3. **V4 scoring loophole (`packages/domain/src/score.ts`):** Under ADR 0005, a ticket failing `V4` (items sum != total) could still reach `0.875 >= 0.85` when `V3` passed and other subscores were `1.0`, allowing a monetary mismatch into the dataset.

Meanwhile, the isolated challenger (`spikes/receipt-corpus/`) — offline SHA-256-pinned `RapidOCR 3.10.1` (`ONNX Runtime 1.32.0` CPU, `PP-OCRv6_small`, `enable_cpu_mem_arena=False`) plus a pure-Python deterministic Tier 0 spatial + monotonic Viterbi + exact integer-atomic parser — was validated end-to-end inside a strict Linux container (`--network=none --cpus=2 --memory=4g --memory-swap=4g --read-only`, non-root `worker`, `Linux 6.6.87.2 x86_64 glibc 2.41`):

- **Cold init:** `1.09 s`, `50.25 MiB` cgroup RAM.
- **21 diverse real receipt photos (Argentina, Mexico, Spain/Catalan, France):** `12/12` complete readable receipts accepted (`35/35` exact audited item totals, 100 % parity with Windows), `0/21` false-accepted monetary errors, `9/9` non-acceptable photos safely abstained (2 payment slips, 5 cropped/partial, 2 OCR-corrupted), `3/3` sideways (`90/270 deg`) photos auto-recovered.
- **40-item tall receipt (`94` regions):** `40/40` exact items and total in `3.87 s` OCR + `12.86 ms` parser (`331.27 MiB` peak cgroup).
- **Linux latency & RAM:** `1.92 s` upright OCR p50 (`2.04 s` overall p50), `5.73 ms` parser p50; `160.92 MiB` working cgroup / `903.30 MiB` peak cgroup (`22.1 %` of 4 GiB, zero swap, `0` OOM across a 50-iteration warm soak at `1.60 s` p50 with flat `903.30 MiB` peak).

## Decision

1. **Replace E4 runtime (`PaddleOCR 3.7.0`) with offline-pinned `RapidOCR >= 3.10` (`ONNX Runtime CPU`, `PP-OCRv6_small`).**
   - Verify exact ONNX model byte sizes and SHA-256 hashes before session creation; run with network disabled (`--network=none` and Python socket guard), `enable_cpu_mem_arena=False`, `intra_op_num_threads=2`, EXIF strip, `<= 4 MP` pixel cap, and bounded `90/180/270 deg` auto-orientation returning the effective image-to-original transform so E7 maps boxes accurately.
   - Retire `PaddlePaddle` from the production worker image (`764 MB` unpacked / `205 MB` compressed on `python:3.12-slim`).
2. **Replace E5 (`Ollama` + `GLM-OCR 0.9B`) with the deterministic Tier 0 spatial parser.**
   - Stage A (polygon deskew + local-slope row chaining + right-edge `u_max` column clustering), Stage B (country-aware tokenizer + strictly acyclic monotonic Viterbi beam `K=5` + deterministic Zone-1/3/4/5 metadata projection to `ticket.v1`), Stage C (exact integer-atomic accounting and 4-state discount classification aligned with `EXTRACTOR-CONTRACT.md` revision 2).
   - Retire `Ollama` and `GLM-OCR` from the production VPS stack. No LLM or GPU is required on the VM.
3. **Close the V4 acceptance loophole with zero-epsilon hard monetary gates.**
   - `V4` requires exact integer-atomic equality (`tolerance = 0`) between `sum(items.importe) - sum(deduct_from_items discounts)` (plus exclusive taxes when `impuestos_incluidos == false`) and `totales.total`.
   - `Aceptado` requires `V4 == ok`, `V5 == ok`, `V6 == ok`, zero blocking Tier 0 abstention flags (`no_es_compra`, `descuento_ambiguo`, `monto_huerfano`, `formato_moneda_ambiguo`, `total_duplicado`, `baja_confianza_numerica`), and `puntaje >= umbral`.
   - `V3` (`cantidad * precio_unitario == importe`) remains strictly diagnostic (never overwrites printed line amounts or rejects legitimate package-level rounding).
4. **Tighten the worker RAM budget to `<= 1.5 GB` peak** (measured `903.3 MiB` peak / `160.9 MiB` working on 4 MP Linux photos), allowing the worker to stay resident alongside PostgreSQL, API, and Caddy on the 3.6 GiB Fluence VM without process juggling.
5. **Preserve all ADR 0005 product, privacy, and infrastructure invariants:**
   - Exactly three final ticket states (`Aceptado`, `Rechazado`, `Error de procesamiento`); no human review queue.
   - Optional informational fiscal ID and QR; online ARCA verification remains out of scope.
   - Strict `DatasetRecord` privacy (HMAC `comercio_id`, `tipo_emisor` gating, PII scrubbing, separate `SELECT`-only DB role, 30-day purge of raw/preprocessed images, OCR lines, and E5 artifacts).
   - Country-module boundary (Argentina active first); PostgreSQL `jobs` queue (`FOR UPDATE SKIP LOCKED`, concurrency 1).
6. **Optional future challenger boundary:**
   - If a larger labeled real Argentine corpus (30-50+ receipts) later exposes a material recall gap on Tier 0, an additive CPU-only Tier 1 (`CRF + LightGBM`) may be evaluated under the same zero-false-accept and `<= 1.5 GB` RAM gates.
   - Pretrained weights under non-commercial licenses (`LayoutLMv3`, `LayoutXLM`, `Nougat` — `CC-BY-NC`) remain permanently excluded.

## Consequences

- **Immediate operational gain:** ~15-20x lower end-to-end CPU latency (`~2 s` vs `~30-40 s`), ~3.5x lower total RAM (`0.9 GiB` peak vs `>3.4 GiB`), zero LLM hallucinations, zero JSON-truncation failures on 40-item receipts, and deterministic zero-retry E5 execution.
- **Required implementation work:**
  1. Extend the Tier 0 parser with a deterministic Zone-1/3/4/5 metadata projector (`comercio`, `comprobante`, `totales`, `pago`) emitting strict `ticket.v1` plus structured discount/abstention diagnostics.
  2. Tighten `packages/domain` (`V4` zero-epsilon default, hard acceptance gates on `V4` and Tier 0 abstention codes, neutral `versions` schema replacing `glm_ocr`/`prompt`).
  3. Swap `apps/api` E4/E5 orchestration to the resident offline RapidOCR + Tier 0 worker (`bridge.ts`, `pipeline.ts`, retiring `ollama.ts` from production execution while keeping Postgres tables and historical rows intact).
  4. Package the Linux worker image (`python:3.12-slim`) into the staging Docker Compose deployment when remote deployment is authorized.
- **Preserved lab boundaries:** Frozen `spikes/receipt-corpus` benchmark modules and the 101-receipt synthetic `test` split remain untouched; historical GLM-OCR/Ollama spike reports remain preserved as evidence.
