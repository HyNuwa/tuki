# Spatial receipt parsing from OCR polygons: research, not implementation

2026-12-16. External primary sources checked on this date; live documentation, model cards, and packages can change.
Scope: primary-source investigation of deterministic spatial parsing, lightweight discriminative ML, constrained small-LLM fallback, and CPU-only VPS OCR runtime bottlenecks for Tuki's Argentine receipt extraction problem. No code, model weights, OCR runtime, dataset, private receipt, or production pipeline specification (`odd/specs/ticket-pipeline.md`, `spikes/s3-extraction/EXTRACTOR-CONTRACT.md`) was modified or executed. No private dataset locators, image hashes, or real user receipt contents appear in this document.

## Executive recommendation

**Do not rely on generative LLMs or end-to-end VLMs as Tuki's primary receipt-structuring layer, and do not fine-tune Qwen 0.8B on the current synthetic corpus to solve real-world receipt extraction.** Tuki's own measured evidence shows that the primary failure mode on real Argentine receipts is not Spanish character reading by OCR—owner inspection of T6e found `PP-OCRv6_small` read 5/5 inspected private descriptions correctly—but rather **2D layout association, multi-line item grouping, VAT/header field contamination, and CPU memory/latency cost** ([ticket-pipeline README](../ticket-pipeline/README.md#L380-L448)).

Adopt a **tiered, evidence-grounded architecture** that treats OCR polygons (`text` + 4-point `polygon` + `score`) as immutable ground evidence and reserves heavier computation strictly for calibrated ambiguous cases:

1. **Tier 0 — Deterministic spatial + constraint parser (~5–20 ms CPU, <20 MB RAM):** Estimate baseline orientation directly from OCR 4-point polygons (do not depend on OpenCV document-contour cropping, which missed 13/13 tested images), chain curled rows locally, infer right-aligned monetary columns without headers, run a **Viterbi / dynamic-programming zone and multi-line item assembler** for Argentine thermal receipt grammar (including Ley 27.743 / RG 5614/2024 `IVA Contenido` and inline VAT-rate annotations), and verify exact integer-atomic arithmetic closure per [Extractor contract rev. 2](../s3-extraction/EXTRACTOR-CONTRACT.md#L69-L79) without ever modifying printed values or fabricating balancing discounts.
2. **Tier 1 — Lightweight discriminative ML ("the missing middle", ~5–50 ms CPU, <100–350 MB RAM):** If Tier 0 leaves a meaningful residual of ambiguous layouts on real receipts, train a **linear-chain CRF** (`CRFsuite`/`sklearn-crfsuite`, BSD/MIT) or **LightGBM** (MIT) line/token tagger plus a pairwise line-to-item edge classifier over engineered 2D spatial, lexical, and arithmetic-compatibility features. If neural layout encoding is later justified by labeled data volume, choose commercially permissive architectures (**LiLT** [MIT, 6.1M layout parameters] paired with an MIT multilingual encoder such as `xlm-roberta-base` or `mdeberta-v3-base`, or **BROS** [Apache-2.0]) quantized to INT8 ONNX Runtime. **Do not adopt LayoutLMv3 or LayoutXLM pretrained weights**: their official weights are licensed under **CC BY-NC-SA 4.0 (non-commercial)**, which conflicts with Tuki's commercial dataset product.
3. **Tier 2 — Optional constrained small-LLM fallback (only on low-confidence/ambiguous receipts):** If a small CPU LLM (`Qwen3.5-0.8B` or `2B` via `llama.cpp`) is retained as a fallback, switch from free-form JSON string generation to **JSON Schema -> GBNF candidate/line-ID selection** (`enum` over observed `line_id` / span IDs + `null`, `additionalProperties: false`, bounded `maxItems`). This mathematically prevents invented numbers and reduces CPU decode latency proportionally to the drop in output tokens. If Tier 0 + Tier 1 clears Tuki's precision/coverage bar, omit Tier 2 from the 4 GB VPS altogether.
4. **Fix two upstream prerequisites before measuring any spatial parser:**
   - **OCR serving & memory safety:** Replace cold per-image subprocesses (`worker.py`, ~10.99 s/image) with a persistent warm worker (`pipeline_worker.py`), enforce a strict pixel cap (`<= 4 MP` or tuned long-edge limit) to avoid high-resolution PaddleOCR 3.x CPU memory blowups (`PaddleOCR#17955`), and run a bounded head-to-head benchmark of pinned `PaddleOCR 3.7.0` versus **`RapidOCR >= 3.10`** running `PP-OCRv6_small` on **ONNX Runtime CPU** with explicit arena shrinkage and `MALLOC_ARENA_MAX=2`.
   - **Synthetic validation gap:** The existing 1,000-receipt synthetic corpus (`ar_core` + `ar_diverse_v1`) prints explicit synthetic prefixes (`CANT`, `PESO KG`, `PRECIO UNIT`, `IMPORTE`) on every numeric field and applies zero rotation, skew, curl, or unlabeled column layouts ([render.py](receipt_lab/render.py#L43-L117)). Build an additive **label-free Argentine thermal receipt generator** (`ar_unlabeled_v1`) and expand the manually annotated real-receipt dev set before judging any parser, while leaving the frozen 101-receipt synthetic test split untouched.

> **Spec boundary:** The current pipeline specification ([odd/specs/ticket-pipeline.md](../../odd/specs/ticket-pipeline.md#L26-L44)) specifies independent image-input `PP-OCRv6` + `GLM-OCR` without rule-based format parsing or human review. Everything proposed below is an isolated research challenger requiring explicit owner approval before changing any production spec, contract, or acceptance policy.

---

## Baseline evidence verified in the Tuki repository

All local architectural claims below were verified directly against repository files on branch `specs/receipt-learning-lab`:

| Local artifact | Verified evidence relevant to spatial parsing | Implications for this design |
|---|---|---|
| [EXTRACTOR-CONTRACT.md](../s3-extraction/EXTRACTOR-CONTRACT.md#L45-L100) | Revision 2 mandates canonical nonnegative integer `Atomic` strings, exact positive `Quantity` strings, four discount accounting states (`deduct_from_items`, `already_in_items`, `informational`, `unknown`), and exact reconciliation `sum(items.lineTotalAtomic) - sum(deduct_from_items) == totalAtomic == fiscalQrAmountAtomic` with zero epsilon. `qty * unitPrice` is strictly diagnostic because package-level rounding can legitimately differ (e.g., `0.666 * 1001 -> 666`, L90, L98). Never overwrite printed prices or fabricate balancing discounts (L51, L65). | Accounting equations must be exact `Decimal`/integer checks, never floating-point. `qty * unit_price ≈ line_total` can score candidate groupings, never mutate printed numbers. Discount classification must require textual/spatial evidence, never "whatever makes the total balance." |
| [receipt_parser.py](../s3-extraction/demo/receipt_parser.py#L4-L68) | Current 68-line draft projects each 4-point polygon to an axis-aligned box, sorts by `(y_center, x_min)`, buckets into rows if `abs(row[0]["y"] - fragment["y"]) <= min(h0, h1) * 0.45` (L24–L30), and matches only 3 single-line regexes (`EXPLICIT`, `TOTAL`, `PARTIAL`, L5–L7) with a static 12-word `NON_ITEMS` denylist (L8). | Fails on rotated/skewed/curled tickets (single anchor `row[0]["y"]`, no baseline angle), fails on all multi-line items, has no zone state machine, ignores right-aligned columns, and lacks discount/tax/tender disambiguation. |
| [worker.py](../s3-extraction/ocr-worker/worker.py#L18-L41), [assets.py](../s3-extraction/ocr-worker/assets.py#L13-L16), [models.json](../s3-extraction/ocr-worker/models.json#L1-L50) | Pins Python 3.12, `paddleocr==3.7.0`, `paddlex==3.7.2`, `paddlepaddle==3.3.1`, `PP-OCRv6_small_det` (~9.8 MB weights) and `PP-OCRv6_small_rec` (~21.1 MB weights), `device="cpu"`, `cpu_threads=2`, `enable_mkldnn=False`, `text_recognition_batch_size=1`, orientation/unwarping disabled. Allows up to 20 MP decoded images (L117). | Cold per-image subprocess startup dominates batch runs ([ocr.py](receipt_lab/ocr.py#L306-L308): median `10.989 s`/fresh image across 100 synthetic images, ~691 MiB sampled job RSS, [README.md](README.md#L211)). 20 MP pixel cap is dangerously wide for PaddleOCR 3.x CPU memory spikes. |
| [pipeline_worker.py](../s3-extraction/ocr-worker/pipeline_worker.py#L69-L162) | Persistent JSON-lines warm worker (`prepare` + `extract`), concurrency 1, caps uploads at `MAX_BYTES = 5 MiB` and `MAX_PIXELS = 4_000_000` (L13–L14). `prepare()` computes Laplacian blur, DCT pHash, EXIF transpose, OpenCV `Canny(50,150)` + largest convex 4-point `approxPolyDP` contour `>= 20%` image area + `warpPerspective`, and `cv2.QRCodeDetector().detectAndDecodeMulti`. | Warm serving infrastructure already exists as a prototype. However, E2's Canny 4-point contour heuristic failed on **13/13 images** in the ticket-pipeline spike ([ticket-pipeline README](../ticket-pipeline/README.md#L282)), proving downstream spatial parsing cannot assume perspective-rectified inputs. |
| [ticket-pipeline README](../ticket-pipeline/README.md#L80-L88), [L270-L274](../ticket-pipeline/README.md#L270-L274), [L380-L448](../ticket-pipeline/README.md#L380-L448), [ASSUMPTIONS.md](../ticket-pipeline/ASSUMPTIONS.md#L15-L28) | Warm `PP-OCRv6_small` (4 threads, `enable_mkldnn=False`, `return_word_box=False`) ran at **3.433 s** p50 (3.632 s max) synthetic and **7.214 s** p50 (11.436 s max) private (`5.980 s` p50 with E2); with `return_word_box=True`, 8.016 s synthetic / 13.339 s private p50 and 881.8 MB–1.03 GB peak RSS. GLM-OCR Q4/Q8/BF16 scored 3/5 strict (4/5 E7) private descriptions only *after* T6e stripped trailing `(21,00)` VAT tags, yet achieved only **1/5 field-only item pairs** (2/5 with a diagnostic next-line evidence fill that also produced **1 wrong amount out of 2 evaluated**), at 24.6–93.0 s/image and **3.39–4.34 GB** sampled family RSS. Untuned `Qwen3.5-0.8B Q8_0` OCR-text-only scored **0/5** private pairs (repeating merchant headers) and 20.33 s p50 / 169.91 s max (2.26 GB model RSS). | PP-OCRv6 is already fast enough (warm) and accurate enough on Spanish text to anchor a spatial parser, while single-pass VLM/small-LLM structuring fails both accuracy and the 3 GB worker RAM target. |
| [README.md](README.md#L297-L363), [paired.py](cloud/paired.py#L1-L175) | Frozen synthetic v2 corpus: 1,000 receipts / 2,094 items (`801 train / 98 dev / 101 test`). On the 98 synthetic dev receipts (49 groups, 65 distinct OCR inputs), untuned `Qwen3.5-0.8B Q8_0` (`llama.cpp` b12359, 2 CPU threads) got **36/98** exact 4-field item lists (literal schema, 9.18 s median, 16,840 output tokens) vs **21/98** (items-only schema, 6.76 s median, 10,245 output tokens), with 12–18 non-null fabrications on expected-null slots. | Even on clean, explicitly labeled synthetic OCR, untuned `0.8B` gets only 36.7% exact lists and still fabricates values in null slots. Latency scales directly with emitted output tokens (~26% faster when output tokens drop ~39%). |
| [render.py](receipt_lab/render.py#L24-L122), [align.py](receipt_lab/align.py#L24-L36), [ar_diverse_v1.json](recipes/ar_diverse_v1.json#L1-L29) | Every rendered synthetic numeric value is preceded by a fixed literal label (`CANT`, `CANTIDAD`, `PESO KG`, `PRECIO UNIT`, `UNIT`, `IMPORTE`, `IMP`, `DESCUENTO`, `TOTAL`). `projection_safe()` strips that exact keyword allowlist. Only two image perturbations exist (`bottom_crop_85px` and `contrast_0.50`/`0.72`). `multiline` is excluded from positives. | Explains why any keyword-anchored parser succeeds on the synthetic corpus and collapses immediately when labels are removed (note: any untracked diagnostic script such as `pilot.py` referenced outside Git was not verified in this repository tree; the structural cause is directly proven by `render.py` L43–L102). |

---

## Pillar 1: Spatial geometry, reading order, and row/column reconstruction from OCR polygons

### Why naive sorting and fixed-threshold y-bucketing fail

Both Tuki's draft [receipt_parser.py](../s3-extraction/demo/receipt_parser.py#L24-L36) and classical PaddleOCR's `sorted_boxes` ([PaddlePaddle/PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR), `tools/infer/predict_system.py`) fail systematically on real mobile receipt photos:

1. **PaddleOCR `sorted_boxes` failure modes:** Classical `sorted_boxes` sorts detected quadrilaterals by top-left corner `(y_0, x_0)` and runs a single adjacent swap pass when `abs(_boxes[i+1][0][1] - _boxes[i][0][1]) < 10` pixels and `x_{i+1} < x_i`. Three defects break real receipts:
   - The `10 px` threshold is **scale-dependent** (too tight on 3000 px phone photos where a single line is 40–70 px tall; too loose on low-res crops).
   - Sorting by top-left `y_0` under a modest **3°–5° rotation** shifts the right-hand price column (`Δx ≈ 600 px`) vertically by `600 * tan(4°) ≈ 42 px`, placing a line's price **above or below** its description by one or more full text rows.
   - A single forward adjacent-swap pass cannot move an out-of-order token left across multiple tokens on the same line.
2. **Tuki `receipt_parser.py` failure modes:** Using `y_center = (min(ys) + max(ys)) / 2` and `height = max(ys) - min(ys)` throws away the **4-point quadrilateral orientation** that `PP-OCRv6_small_det` already predicts. Comparing each incoming fragment only against `row[0]["y"]` (the leftmost/earliest anchor) with threshold `0.45 * min(h_0, h_1)` fails when:
   - The receipt is tilted even 2°–4° (vertical drift across the width exceeds `0.45 * h`).
   - Thermal paper is **curled or wrinkled**, creating non-uniform local baseline slopes (top tilted +4°, bottom tilted -3°).
   - Perspective foreshortening shrinks line height near the top edge relative to the bottom edge.
   - A short superscript/punctuation token (`$`, `*`, `A`) shrinks `min(h_0, h_1)`, rejecting legitimate row neighbors.
3. **E2 OpenCV rectification does not save downstream parsing:** In Tuki's spike, `Canny(50, 150)` + largest convex 4-point `approxPolyDP` (`>= 20%` area) found **0 qualifying contours across all 13 synthetic and private images** ([ticket-pipeline README](../ticket-pipeline/README.md#L282)). Real receipt photos frequently have low table/paper contrast, cropped edges, curved paper boundaries, or fingers holding the ticket. Therefore, **geometry correction must operate in OCR-polygon coordinate space**, independent of whether E2 succeeded.

### Primary-source reading-order and layout algorithms

| Method / Library | Primary Source | Core Mechanism | Fit for Narrow Thermal Receipts |
|---|---|---|---|
| **PaddleOCR `sorted_boxes`** | [PaddlePaddle/PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (`predict_system.py`) | Sort by top-left `(y, x)` + fixed `10 px` adjacent swap. | **Insufficient.** Breaks on skew > 1–2° and across varying resolutions. |
| **docTR `DocumentBuilder`** | [mindee/doctr](https://github.com/mindee/doctr) (`doctr/models/builder.py`) | `resolve_lines` / `resolve_blocks` spatial clustering using relative coordinates, `y_center`, vertical/horizontal overlap, and gap proximity. Maintainers advise `resolve_blocks=False` when multi-column/tabular layouts merge erroneously. | **Partial.** Good baseline for line clustering after deskew, but block grouping merges columns on receipts unless disabled. |
| **Recursive X-Y Cut** | Nagy & Seth (ICPR 1984); Ha, Haralick & Phillips (ICDAR 1995) | Alternates horizontal/vertical projection valleys on connected-component bounding boxes to build an X-Y tree. | **Fragile alone on skewed/dense receipts.** Any skew closes projection valleys; receipts have ragged-left descriptions next to right-aligned prices that are better grouped row-first, then column-classified. |
| **XY-Cut++** | Liu, Li & Wei (2025), [arXiv:2504.10258](https://arxiv.org/abs/2504.10258) | Adds pre-masking for full-width/cross-column headers, tables, and figures, multi-granularity density splitting, and geometry-aware IoU cross-modal re-insertion. | **Strong for multi-column PDFs/papers; overkill for 1-column receipts**, though its pre-masking principle (separating full-width banners/footers from tabular columns) translates cleanly to receipt zones. |
| **Docling `ReadingOrderPredictor`** | Docling technical report (2025), [arXiv:2501.17887](https://arxiv.org/abs/2501.17887); [docling-project/docling](https://github.com/docling-project/docling) (`reading_order_rb.py`) | Rule-based spatial graph + vertical/horizontal overlap + DFS traversal partitioning headers, body, and footers. | **Good design reference** for deterministic, zero-ML reading order and header/body/footer partitioning. |
| **LayoutReader** | Wang et al. (EMNLP 2021), [arXiv:2108.11591](https://arxiv.org/abs/2108.11591) | LayoutLM-based seq2seq neural reading-order predictor trained on ReadingBank. | **Unnecessary overhead** for narrow single-column receipts; suffers word-vs-line granularity mismatches and adds transformer latency. |

### Recommended polygon-space geometry pipeline for Tuki

Because `PP-OCRv6_small_det` outputs 4-point polygons `p0, p1, p2, p3` (ordered clockwise starting top-left) in decoded pixel space ([worker.py](../s3-extraction/ocr-worker/worker.py#L151-L163)), Tuki already has the local baseline vectors needed to deskew and reconstruct rows without touching pixels:

1. **Global baseline angle estimation (robust to outliers):**
   - For each polygon whose aspect ratio `width / height >= 2.0` (excluding tall/square single characters or noise), compute top-edge angle `atan2(p1.y - p0.y, p1.x - p0.x)` and bottom-edge angle `atan2(p2.y - p3.y, p2.x - p3.x)`.
   - Take the **length-weighted median angle** $\theta$ (immune to 90° vertical margin barcodes or rotated stamps). Rotate all polygon vertices by $-\theta$ around the receipt centroid into a normalized `(u, v)` coordinate frame (`u` = along-line horizontal, `v` = top-to-bottom vertical).
   - Detect upside-down (180°) or sideways (90°/270°) tickets via a fast check on $\theta$ plus header/total vertical order (if `TOTAL` / `CAE` lies near the top and merchant/CUIT near the bottom, reject or flag orientation mismatch rather than misparsing).
2. **Local-slope horizontal row chaining (handles curled and wrinkled thermal paper):**
   - A single global rotation leaves residual curvature on crumpled thermal paper. Instead of bucketing against a static row anchor `row[0]["y"]`, build a **directed left-to-right horizontal neighbor graph**:
   - Two deskewed boxes $A$ (left) and $B$ (right, $u_{\text{mid}}(B) > u_{\text{mid}}(A)$) are same-row candidates when:
     1. **Normalized vertical overlap** (1D vertical intersection-over-minimum): $\text{vIoMin}(A, B) = \frac{\max(0, \min(v_{\max}^A, v_{\max}^B) - \max(v_{\min}^A, v_{\min}^B))}{\min(h_A, h_B)} \ge \tau_v$ (e.g., $\tau_v = 0.45$, using `max(h_A, 0.6 * h_median)` in the denominator so tiny `$` symbols do not collapse the denominator).
     2. **Local baseline extrapolation** across wide horizontal gaps (e.g., description on the left, price on the right): extrapolate the local baseline slope estimated from nearby wide boxes (e.g., weighted median slope within a vertical band of $\pm 3 h_{\text{median}}$) across $\Delta u = u_{\min}(B) - u_{\max}(A)$, checking that $|v_{\text{mid}}(B) - \hat{v}_{\text{projected}}(u_{\min}(B))| \le 0.45 \cdot h_{\text{local}}$.
     3. **Mutual best horizontal match (Hungarian / greedy nearest-right with no cross-row jumping):** Each box links to at most one immediate right neighbor whose projected baseline error is minimal, preventing a skewed line from stealing the price of the row below.
   - Connected chains form **logical printed lines**, sorted internally by `u_min` and vertically by median `v_mid`, while preserving every original `region_id` (`L1..Ln`) and character offset map.
3. **Header-free column inference via right-edge (`u_max`) alignment:**
   - Thermal POS printers operate on fixed character-column widths (commonly 32, 40, 42, or 48 monospace columns) and **right-justify monetary amounts**.
   - Collect all numeric/monetary spans across the middle body of the receipt, normalize `u_min, u_max` to `[0, 1]` relative to the body's 5th–95th percentile horizontal extent `[u_left, u_right]`, and cluster **right edges (`u_max_norm`)** using 1D kernel density estimation (KDE) or 1D DBSCAN (`eps ≈ 0.03–0.05` of receipt width).
   - The dominant rightmost peak (`u_max_norm >= 0.85`, high line frequency) identifies the **line-amount column** without needing any `IMPORTE` header. Secondary peaks (e.g., `u_max_norm` around `0.55–0.75` or left-anchored `u_min_norm <= 0.15`) reveal tabular `UNIT PRICE` and `QTY` columns when present.
   - Critically, column geometry serves as a **feature**, not a brittle hard cut: receipts mix 1-line rows (`YERBA MATE 500G         4.200,00`), 2-line rows (`LECHE ENTERA 1L` / `2 x 1.500,00            3.000,00`), weighted rows (`0,500 kg x 5.666,45     2.833,23`), and wrapped 2-line descriptions (`GALLETITAS DULCES` / `CHOCOLATE 200G          1.850,00`).

---

## Pillar 2: Zone segmentation and structural parsing for Argentine thermal receipts

### Template-free zone segmentation

Real receipts share a nearly universal macro-structure across merchants even when column layouts differ radically:

```text
[ZONE 1: HEADER]          Merchant legal/fantasy name, CUIT, IVA condition, address,
                          PV/Nro comprobante, date/time, Factura/Ticket B/C/A
       |  (transition: first item-pattern row or explicit column header)
[ZONE 2: ITEM_BLOCK]      Repeating rhythmic rows: descriptions, multipliers (qty x unit),
                          right-aligned line amounts, inline item discounts / VAT tags
       |  (transition: SUBTOTAL / TOTAL / DESCUENTO GENERAL / IVA CONTENIDO anchor)
[ZONE 3: SUMMARY_TOTALS]  Subtotal, receipt-level discounts/surcharges, tax summaries
                          (IVA 21%, Ley 27.743 IVA Contenido), TOTAL
       |  (transition: payment keyword or post-TOTAL lines)
[ZONE 4: TENDER_PAYMENT]  EFECTIVO, TARJETA DEBITO/CREDITO, MERCADO PAGO / QR,
                          SU PAGO, VUELTO / CAMBIO, installments / card last-4 (PII!)
       |  (transition: CAE/CAEA, fiscal legend, thank-you footer, QR)
[ZONE 5: FISCAL_FOOTER]   CAE, Vto CAE, "CF" fiscal logo text, ARCA QR, promos/social
```

Key design principle: **never treat post-`TOTAL` lines or `HEADER` lines as merchandise items**, and **never rely solely on a flat denylist regex** like [receipt_parser.py](../s3-extraction/demo/receipt_parser.py#L8). In Tuki's T6e error analysis, `Qwen3.5-0.8B` copied merchant headers into item descriptions and `GLM-OCR` emitted `TOTAL`/`SUBTOTAL` rows as extra items ([ticket-pipeline README](../ticket-pipeline/README.md#L433-L441)). Enforcing a monotonic zone boundary eliminates both classes of errors structurally.

### Argentine thermal receipt grammar and regulatory realities (2025–2026)

Any parser targeting Argentina (`es-AR`) must explicitly handle local conventions and recent fiscal law changes:

1. **Ley 27.743 / ARCA RG 5614/2024 (*Régimen de Transparencia Fiscal al Consumidor*):** Published in Argentina's Boletín Oficial on 2024-12-13, mandatory for large enterprises since **2025-01-01** and for all *Responsables Inscriptos* issuing consumer-facing tickets/Facturas B since **2025-04-01** (Boletín Oficial / ARCA RG 5614/2024). Receipts now routinely print a dedicated footer/summary block containing:
   - `Régimen de Transparencia Fiscal al Consumidor (Ley 27.743)` (or abbreviated `TRANSPARENCIA FISCAL LEY 27743`)
   - `IVA Contenido: $ ...`
   - `Otros Impuestos Nacionales Indirectos: $ ...`
   Because these lines contain right-aligned monetary amounts directly below `TOTAL` or between `SUBTOTAL` and `TOTAL`, a naive "text + right-aligned money = item" parser will misclassify `IVA Contenido` as a purchased product or double-count it as a tax surcharge (in Argentina, consumer B/C prices already include VAT; [ticket-pipeline.md](../../odd/specs/ticket-pipeline.md#L532)).
2. **Inline per-item VAT-rate annotations:** Many Argentine fiscal controllers print the VAT rate inline with the product description—e.g. `(21,00)`, `(10,50)`, `(21.00%)`, `(0,00)`—exactly the pattern that caused **4/5** of GLM-OCR's raw private description failures in Tuki T6e ([ticket-pipeline README](../ticket-pipeline/README.md#L386-L391)). Crucially, a parenthesized VAT rate like `(21,00)` must **never** be tokenized as a monetary amount or quantity.
3. **Argentine monetary & quantity lexemes:**
   - Standard Argentine format: `.` thousands separator, `,` decimal separator (`1.570,45`, `24.500,00`, `850,00`).
   - Mixed POS systems (especially older Epson/Hasar fiscal controllers or imported software): dot-decimal (`1570.45`, `0.500`), space-separated thousands (`1 570,45`), leading currency/sign (`$`, `-$`, `$ -`, trailing `-` such as `50,00-`).
   - **OCR-dropped punctuation risk:** Low-contrast thermal prints frequently drop commas/dots (`157045` or `1570 45`). Per [EXTRACTOR-CONTRACT.md](../s3-extraction/EXTRACTOR-CONTRACT.md#L49-L51), the parser must **never silently invent a decimal point**; if a number lacks an unambiguous decimal format at the trusted scale, flag `ambiguous_money_format` and route to review (or check whether OCR confidence on the delimiter gap is degraded).
   - **Multiplier expressions:** `2 x 1.500,00`, `2X1500,00`, `2 * 1500.00`, `2 @ 1500,00`, `0,500 KG x 5.666,45`, `0.750kg x $4.200,00`, `2 UN x 850,00`, `2,000 / 1.500,00`.
   - **Product-internal numbers vs quantities:** Product names routinely embed pack sizes (`COCA 1.5L`, `LCHE ENT 1L`, `GALL AGUA 3X100G`, `HUEVOS X12`, `PAPEL HIG 4X30M`, `HARINA 000 1KG`; cf. [ar_diverse_v1.json](recipes/ar_diverse_v1.json#L14-L27)). A multiplier inside a product description (`3X100G`, `X12`) is followed by a unit (`G`, `ML`, `M`, `UN`, or end of description) and has **no monetary unit price**—this cleanly distinguishes it from a purchase multiplier `3 x 1.200,00`.
4. **Discounts, promotions, tenders, and PII boundaries:**
   - Discount lexemes: `DESC`, `DESCUENTO`, `BONIF`, `BONIFICACION`, `DTO`, `AHORRO`, `PROMO`, `OFF`, `2X1`, `3X2`, `2DA UNIDAD`, `OFERTA`, plus negative monetary signs (`-500,00`, `500,00-`).
   - Tender/payment lexemes: `EFECTIVO`, `EFVO`, `TARJ`, `DEBITO`, `CREDITO`, `VISA`, `MASTER`, `MAESTRO`, `CABAL`, `AMEX`, `MERCADO PAGO`, `MP`, `MODO`, `QR`, `TRANSFERENCIA`, `CUENTA DNI`, `BILLETERA`, `SU PAGO`, `PAGADO`, `VUELTO`, `CAMBIO`, `CUOTAS`.
   - Fiscal & PII boundary markers: `CUIT`, `CUIL`, `DNI`, `ING. BRUTOS`, `INICIO ACT`, `PV`/`PTO VTA`, `CAE`, `CAEA`, `VTO`, `CONSUMIDOR FINAL`, `C.F.`, `TARJETA ****`, `LOTE`, `CUPON`.

### Finite-state / dynamic-programming (Viterbi) sequence and row assembler

Instead of matching each line independently with brittle monolithic regexes, model the deskewed logical lines `y_1, ..., y_T` as a **structured sequence labeling + item-assembly problem** solvable in $O(T \cdot K^2)$ time (<1 ms for $T \le 150$ lines) via **Viterbi dynamic programming** (and directly upgradeable to a learned CRF/LightGBM emission model in Tier 1 without changing the decoder):

- **Line-level state set $\mathcal{S}$ (14 states):**
  1. `HEADER` (zone 1)
  2. `COL_HEADER` (optional table header row, e.g., `CANT  DESCRIPCION  P.UNIT  IMPORTE`, zone 1→2 transition)
  3. `ITEM_FULL` (1-line item: description + right-aligned amount, optionally with inline `qty x unit`)
  4. `ITEM_QTY_LEAD` (leading quantity/unit-price line preceding description, e.g., `2 x 1.500,00` or `0,500 kg x 5.666,45`)
  5. `ITEM_DESC_LEAD` (description-only line awaiting its price/multiplier line, or first line of a wrapped description)
  6. `ITEM_DESC_CONT` (wrapped continuation of a product description, possibly carrying the trailing right-aligned amount)
  7. `ITEM_DETAIL_TRAIL` (trailing `qty x unit [amt]` line belonging to the preceding `ITEM_DESC_LEAD`)
  8. `ITEM_DISC` (item-scoped discount line immediately following an item, e.g., `BONIF 20%  -300,00` or `AHORRO YA INCLUIDO -200,00`)
  9. `SUBTOTAL` (zone 2→3 transition)
  10. `RECEIPT_DISC` (receipt-level discount in summary zone)
  11. `TAX_INFO` (informational tax / `IVA Contenido` / `Ley 27.743` line)
  12. `TOTAL` (zone 3 terminal anchor; transitions strictly into `TENDER`/`TAX_INFO`/`FOOTER`, never back to `ITEM_*`)
  13. `TENDER` (zone 4 payment/change lines)
  14. `FOOTER` (zone 5 fiscal/CAE/QR/promo footer)

- **Hard structural transition constraints (illegal transitions get $-\infty$):**
  - Zone monotonicity: once `TOTAL` (or `TENDER` / `FOOTER`) is entered, transitions back to `ITEM_*` are forbidden (preventing post-total tenders or `IVA Contenido` lines from becoming merchandise).
  - Attachment completeness: `ITEM_QTY_LEAD` must be followed by `ITEM_DESC_LEAD`/`ITEM_FULL`/`ITEM_DESC_CONT`; `ITEM_DETAIL_TRAIL` and `ITEM_DISC` can only follow an active item; `ITEM_DESC_LEAD` must close with an amount-bearing state before `SUBTOTAL`/`TOTAL` (otherwise the item is flagged incomplete/unresolved).
  - Multi-line assembly supports **all four real Argentine POS idioms**:
    - *Idiom A (1-line):* `ITEM_FULL` → `(desc, [qty, unit], line_amt)`
    - *Idiom B (qty-first 2-line, common in Argentine supermarkets like Carrefour/Coto/Dia):* `ITEM_QTY_LEAD` (`2,000 x 1.500,00`) + `ITEM_FULL`/`ITEM_DESC_CONT` (`LECHE ENTERA 1L   3.000,00`)
    - *Idiom C (desc-first 2-line):* `ITEM_DESC_LEAD` (`LECHE ENTERA 1L`) + `ITEM_DETAIL_TRAIL` (`2 x 1.500,00   3.000,00`)
    - *Idiom D (wrapped description):* `ITEM_DESC_LEAD` + `ITEM_DESC_CONT` (left-aligned, no price, small vertical gap $\Delta v \le 1.3 h$) + price on final line.

- **Beam search (`K = 3..5` top decodings):** Retaining the top-$K$ Viterbi hypotheses allows Pillar 3's exact-decimal accounting checker to score structural ambiguities (for example, whether an ambiguous line between two items is a wrapped description or a separate zero-price promo note) *without* inventing numbers.

---

## Pillar 3: Arithmetic and accounting constraints as disambiguation and calibrated confidence

### Primary-source grounding in document extraction literature

Receipt and invoice extraction benchmarks—**CORD** (Park et al., NeurIPS 2019 Document Intelligence Workshop, [OpenReview](https://openreview.net/forum?id=SJl3z659UH), [clovaai/cord](https://github.com/clovaai/cord)), **SROIE** (Huang et al., ICDAR 2019, [arXiv:2103.10213](https://arxiv.org/abs/2103.10213)), and **DocILE** (Šimsa et al., ICDAR 2023, [arXiv:2302.05658](https://arxiv.org/abs/2302.05658), explicitly benchmarking Line Item Recognition)—demonstrate that token classification alone frequently confuses subtotals, taxes, tenders, and item totals. Across receipt/invoice parsing research, structural decoding is combined with:

- **Exact pairwise & global arithmetic verification** (checking `qty * unit_price ≈ line_total` and `sum(line_totals) - discounts == total`),
- **Constraint optimization / ILP or graph decoding** (e.g., SPADE's directed semantic dependency graph, Hwang et al., ACL 2021 [arXiv:2005.00642], and graph + ILP post-processing to enforce one-to-one field attachment without overlapping spans), and
- **Calibrated selective prediction** (Guo et al., ICML 2017 [arXiv:1706.04599]; Geifman & El-Yaniv, NeurIPS 2017 [arXiv:1705.08500]), where a system explicitly **abstains** (routes to review/rejection) when uncertainty exceeds a calibrated risk bound rather than emitting a forced parse.

### Applying arithmetic constraints safely under Tuki's Extractor Contract

Tuki's [EXTRACTOR-CONTRACT.md](../s3-extraction/EXTRACTOR-CONTRACT.md#L45-L100) establishes strict non-fabrication boundaries that eliminate several tempting but dangerous shortcuts:

| Constraint / Signal | Allowed Role in Tuki | Explicitly Prohibited |
|---|---|---|
| **Exact integer-atomic representation** | Parse every monetary string with `Decimal` / exact integer scaling at the trusted currency/scale context; zero `float` arithmetic. | Silently assuming scale 2 when precision exceeds scale, or rounding/truncating printed amounts. |
| **Per-item multiplication (`qty * unit_price ≈ line_total`)** | **Soft disambiguation signal** to distinguish `(qty, unit_price, line_total)` column roles and score top-$K$ Viterbi multi-line groupings. Allow small package-rounding tolerance as a *diagnostic* signal (`EXTRACTOR-CONTRACT.md` L51, L79, L90, L98). | Overwriting a printed `unit_price` or `line_total` to make multiplication exact, or rejecting a valid receipt solely because package-level rounding differs by 1 atomic unit (`0.666 * 1001 -> 666`). |
| **Receipt reconciliation (`sum(items) - sum(deduct_from_items) == total`)** | **Hard verification gate** (zero epsilon, exact equality at trusted scale) for high-confidence acceptance, plus optional exact cross-check against offline-decoded ARCA QR `importe` ([ASSUMPTIONS.md](../ticket-pipeline/ASSUMPTIONS.md#L40)). | Inventing a balancing discount, dropping an item so the rest sum to `total`, or flipping a discount's `accounting` label (`deduct_from_items` vs `already_in_items` vs `informational`) *solely* because it makes the sum balance (`EXTRACTOR-CONTRACT.md` L65). |
| **Unexplained numeric-line coverage** | Every OCR line inside the item/summary zone containing a monetary token must be accounted for (item, discount, subtotal, tax summary, total, or tender). Any orphan money line in the item zone forces confidence down / review (aligns with `ticket-pipeline.md` §6–8 coverage subscore). | Silently discarding unparsed numeric lines (`receipt_parser.py` puts them in `unresolvedLines`, which must block auto-acceptance). |

### Preventing "lucky balancing" false positives

A major trap in naive constraint-based receipt parsers is **accidental arithmetic closure** on a wrong extraction. Examples:

1. **Subset-sum cherry-picking:** If a receipt has 5 items plus a `SUBTOTAL`, `EFECTIVO`, and `VUELTO`, unconstrained subset-sum over all printed numbers can easily find a spurious subset summing to `TOTAL` (for example, treating `SUBTOTAL` as a single item, or including a tender + change pair). **Mitigation:** Never run unconstrained subset-sum over arbitrary numbers; only test exact closure on structurally valid Viterbi parses whose zone boundaries are supported by spatial/lexical evidence.
2. **Discount double-deduction / mislabeling:** A receipt prints gross item `1000`, item discount `100`, net line `900`, and a footer `USTED AHORRO $100`. Labeling the footer as `deduct_from_items` breaks accounting; conversely, labeling an un-deducted discount as `already_in_items` when an item was missed can accidentally balance. **Mitigation:** Require **independent lexical/sign/position evidence** for discount accounting (`AHORRO YA INCLUIDO` / `USTED AHORRO` / `TOTAL AHORRO` -> `informational` or `already_in_items`; negative line in summary zone -> `deduct_from_items`; ambiguous -> `unknown`, which *must* route to review per `EXTRACTOR-CONTRACT.md` L61).
3. **Zero-priced merchandise vs promotional banners:** Retain genuine zero-priced items (`1 x 0,00  0,00`) while excluding non-merchandise labels (`ENVASE SIN CARGO` without quantity/price columns, or `0% INTERES`).

### Calibrated confidence and selective routing policy

Per Guo et al. (ICML 2017, [arXiv:1706.04599](https://arxiv.org/abs/1706.04599)) and Geifman & El-Yaniv (NeurIPS 2017, [arXiv:1705.08500](https://arxiv.org/abs/1705.08500)), uncalibrated heuristic scores or neural softmax maxima are systematically overconfident and cannot be thresholded blindly. A receipt should be eligible for **Tier 0 deterministic acceptance** only when **all** hard gates pass simultaneously:

1. **Geometric integrity:** Global skew estimate converged (sufficient wide boxes, low angular dispersion) and zero cross-row polygon collision ambiguity in the item zone.
2. **Zone clarity:** Exactly one unambiguous `TOTAL` anchor; monotonic zone transitions; zero orphan monetary tokens inside `ITEM_BLOCK`.
3. **OCR legibility:** Mean OCR recognition score across extracted monetary/quantity spans exceeds a calibrated floor (and no low-confidence delimiter ambiguity).
4. **Exact accounting closure:** `reconciledTotal == totalAtomic` with zero epsilon, zero `unknown` discounts, zero negative item/receipt totals, and exact match with ARCA QR `importe` whenever a valid QR decoded.
5. **Hypothesis margin:** In beam-search Viterbi (or Tier 1 CRF/LightGBM), the score margin between the top-1 and top-2 structurally distinct parses exceeds a dev-calibrated threshold (if two different item groupings both close arithmetically, **abstain and route to fallback/review**).

When a Tier 1 ML scorer is introduced, calibrate its probabilities on a held-out dev split via **temperature scaling** (single scalar $T$, Guo et al. 2017) or isotonic regression, and pick the abstention threshold from the empirical **risk-coverage curve** (Geifman & El-Yaniv 2017) targeting near-zero false-accepted monetary errors (`ticket-pipeline.md` §10 L480).

---

## Pillar 4: The "missing middle" — lightweight CPU-fast ML models between pure rules and small LLMs

Between hand-written heuristics and generative LLMs (Qwen 0.8B/2B, GLM-OCR) sits a rich family of **discriminative sequence-labeling, graph/edge-classification, and layout-aware encoder models**. Critically, discriminative span taggers and edge classifiers **cannot hallucinate numbers or product names**—they can only label or link observed OCR regions.

### 1. Classical ML: Linear-Chain CRF + Gradient Boosted Trees (LightGBM / XGBoost)

- **Architecture:** Two tiny models operating on the deskewed OCR regions/lines from Pillar 1:
  1. **Token/Line Sequence Tagger (Linear-Chain CRF via [CRFsuite](https://github.com/chokkan/crfsuite) / [sklearn-crfsuite](https://github.com/TeamHG-Memex/sklearn-crfsuite), BSD/MIT):** Labels each line (or intra-line token) with BIO tags (`B-DESC`, `I-DESC`, `QTY`, `UNIT_PRICE`, `LINE_AMT`, `ITEM_DISC`, `RECEIPT_DISC`, `SUBTOTAL`, `TAX_INFO`, `TOTAL`, `TENDER`, `HEADER`, `FOOTER`) using Viterbi exact decoding over transition potentials.
  2. **Pairwise Line-to-Item Edge Classifier ([LightGBM](https://github.com/microsoft/LightGBM), Ke et al., NeurIPS 2017, MIT):** Given candidate pairs `(line_i, line_j)` within a small vertical window ($\le 3$ lines), predicts `P(same_item | features)` to attach wrapped descriptions, `qty x unit` sublines, and item-level discounts cleanly across arbitrary merchant templates.
- **Engineered feature set (zero heavy embeddings needed):**
  - *2D layout features:* normalized `(u_min, u_max, v_mid, width, height)`, distance to detected right-aligned price column peak, vertical gap to previous/next line in units of `h_median`, indentation delta $\Delta u_{\min}$, relative page position `v / H`.
  - *Lexical / shape features:* regex token classes (money, signed money, quantity, multiplier `x`/`*`, VAT-rate parentheses `(21,00)`, currency symbol, uppercase ratio, digit ratio, Spanish keyword flags for `TOTAL`/`SUBTOTAL`/`IVA`/`BONIF`/`EFECTIVO`/`CUIT`/`CAE`), plus character n-grams (3–4-grams) for unseen abbreviations.
  - *Arithmetic compatibility features (for pairwise/row candidates):* whether `qty * unit ≈ right_amt` within 1% / package rounding, whether candidate item amounts sum monotonically toward the largest summary number, whether a discount magnitude is $\le$ preceding item's `line_amt`.
- **Why this is the strongest Tier 1 candidate for Tuki:**
  - **CPU latency & RAM:** Inference runs in **single-digit milliseconds** (typically <5–20 ms per receipt on 1–2 CPU cores; exact Tuki numbers require local measurement) with **<50–100 MB RAM** total (model artifacts are a few hundred KB to a few MB).
  - **Data efficiency:** Because 2D geometry, number syntax, and arithmetic invariants are explicitly encoded as features, CRF + LightGBM learns effectively from **100–500 labeled real receipts** (plus label-free synthetic pre-bootstrapping), whereas neural transformers typically require thousands of real documents to generalize cleanly across unseen POS templates.
  - **Zero hallucination & full explainability:** Feature importances and Viterbi margins expose exactly why a line was tagged or rejected.

### 2. Compact Layout-Aware Encoders (ONNX Runtime CPU INT8/FP32)

If Tuki accumulates 1,000+ diverse manually labeled real receipts and needs stronger lexical-semantic disambiguation (e.g., separating obscure Spanish product descriptions from unfamiliar merchant/promo headers), compact text+layout encoders are vastly faster and safer than generative LLMs—**provided commercial licensing is respected**:

- **LiLT (Language-Independent Layout Transformer)** — Wang et al. (ACL 2022), [arXiv:2202.13669](https://arxiv.org/abs/2202.13669), [jpWang/LiLT](https://github.com/jpWang/LiLT):
  - **License:** **MIT License** (code and pretrained layout weights).
  - **Architecture:** Decouples a lightweight **6.1M-parameter** 12-layer layout transformer (`hidden_size=192`, ~21 MB checkpoint) from the text transformer via bidirectional attention complementation (BiACM). Can pair directly with any off-the-shelf multilingual or Spanish encoder without pretraining a multimodal backbone from scratch.
  - **Spanish / multilingual compatibility:** Evaluated on multilingual **XFUND** (including Spanish `es`) for both Semantic Entity Recognition (SER) and Relation Extraction (RE), matching or outperforming heavier multimodal baselines like LayoutXLM. Compatible commercially-licensed backbones on Hugging Face include **`FacebookAI/xlm-roberta-base`** (MIT, ~278M params) and **`microsoft/mdeberta-v3-base`** (MIT, ~278M params). *(Note: Spanish `PlanTL-GOB-ES/roberta-base-bne` was Apache-2.0, but its original Hugging Face weights repository has been deprecated/removed by maintainers—do not pin it.)*
- **BROS (BERT Relying On Spatiality)** — Hong et al. (AAAI 2022), [arXiv:2108.04539](https://arxiv.org/abs/2108.04539), [clovaai/bros](https://github.com/clovaai/bros):
  - **License:** **Apache-2.0 License**.
  - **Architecture:** Text + 2D relative spatial position encoding over all 4 bounding-box corners (no heavy visual CNN/ViT backbone) + Area-Masked Language Modeling. Explicitly evaluated on **CORD** for both entity extraction and **entity linking/grouping** (grouping menu name, count, unit price, and line price into items), making its architecture directly aligned with Tuki's multi-line receipt grouping problem. Base English checkpoint is ~110M params (BERT-base scale); Spanish generalization requires a multilingual/Spanish BERT initialization + fine-tuning.
- **LayoutLMv3 & LayoutXLM — LICENSE BLOCKER for Tuki:**
  - **LayoutLMv3** — Huang et al. (ACM MM 2022), [arXiv:2204.08387](https://arxiv.org/abs/2204.08387) (~125M base / ~357M large; unified text + ViT image patches).
  - **LayoutXLM** — Xu et al. (2021), [arXiv:2104.08836](https://arxiv.org/abs/2104.08836) (~345M base / ~625M large with ResNeXt101-FPN visual backbone; multilingual XFUND).
  - **Critical finding:** While Hugging Face `transformers` wrapper code is Apache-2.0, the **official Microsoft Research pretrained model weights for both LayoutLMv3 and LayoutXLM are released under CC BY-NC-SA 4.0 (NonCommercial)**. They **cannot** be used in a commercial receipt-dataset product without retraining from scratch on permitted data.

### 3. Graph-Based and Structured Dependency Models (Architectural Inspiration)

Several primary-source document IE architectures formalize receipt/invoice extraction as 2D graph or dependency parsing rather than flat BIO tagging:
- **SPADE** (Hwang et al., Findings of ACL 2021, [arXiv:2005.00642](https://arxiv.org/abs/2005.00642)): Models semi-structured documents as a directed spatial dependency graph of tokens (handling arbitrary nesting and multi-line item grouping without fixed templates).
- **PICK** (Yu et al., ICPR 2020, [arXiv:2004.07464](https://arxiv.org/abs/2004.07464)): Combines graph learning and graph convolution (GLCN) over OCR text and layout segments, followed by BiLSTM-CRF decoding.
- **GraphIE** (Qian et al., NAACL 2019, [N19-1082](https://aclanthology.org/N19-1082/)) and **DocStruct** (Wang et al., Findings of EMNLP 2020, [arXiv:2010.11685](https://arxiv.org/abs/2010.11685)): Graph/hierarchy edge prediction for non-sequential key-value and table relations.
- **CUTIE** (Zhao et al., 2019, [arXiv:1903.12363](https://arxiv.org/abs/1903.12363)) and **CloudScan** (Palm et al., ICDAR 2017, [arXiv:1708.07403](https://arxiv.org/abs/1708.07403)): Early configuration-free CNN-grid and RNN invoice/receipt extractors demonstrating that 2D spatial grids / sequence models beat merchant templates.

**Practical takeaway for Tuki:** You do not need to deploy a bespoke PyTorch GNN stack to get SPADE/DocStruct's core advantage. Pairing a **node classifier** (CRF / LightGBM / LiLT token tagger) with a **directed pairwise edge classifier** (LightGBM or a small bilinear head predicting `parent_item(line_j) = line_i`) captures the exact same 2D dependency graph at a fraction of the RAM and engineering cost.

### 4. Why End-to-End VLMs / Seq2Seq Decoders Fail the 2–3 vCPU / 4–8 GB VPS Budget

- **Donut** (Kim et al., ECCV 2022, [arXiv:2111.15664](https://arxiv.org/abs/2111.15664), [clovaai/donut](https://github.com/clovaai/donut), MIT, ~200–250M params, Swin encoder + mBART autoregressive decoder), **Nougat** (Blecher et al., 2023, [arXiv:2308.13418](https://arxiv.org/abs/2308.13418), ~250–350M params, weights **CC-BY-NC 4.0**), **Florence-2** (Xiao et al., 2023, [arXiv:2311.06242](https://arxiv.org/abs/2311.06242), MIT, ~232M base / ~771M large), and Tuki's already-benchmarked **GLM-OCR** (~0.9B) share three structural liabilities on a CPU-only VPS:
  1. **Autoregressive decode scales linearly with receipt length:** Generating structured JSON for a 40-item receipt requires ~1,500–3,000 sequential decoder steps on CPU, causing latency spikes and truncation risk.
  2. **No intrinsic pixel-span provenance:** Because pixel-to-JSON decoders generate text freely, they can hallucinate digits, drop decimals, or emit summary rows as items (as verified in Tuki's T6e spike, where GLM-OCR reached 3.4–4.3 GB RSS and 28–93 s/image yet recovered only 1/5 field-only private item pairs).
  3. **Duplicate compute when OCR is already mandatory:** Tuki requires `PP-OCRv6` polygons for evidence anchoring and PII redaction ([ticket-pipeline.md](../../odd/specs/ticket-pipeline.md#L32-L39)). Running a second vision encoder on the same image wastes both RAM and CPU seconds.

### Side-by-side comparison of structuring paradigms (2–3 vCPU, 4–8 GB RAM VPS)

*Note: Exact CPU latency and RSS for unrun candidates (Tier 0, CRF/LightGBM, INT8 LiLT/BROS, Donut) are engineering order-of-magnitude profiles derived from parameter counts and architecture class, **not** local Tuki benchmarks; Tuki-measured figures are explicitly marked `(measured)`.*

| Approach | Typical CPU Latency (2–3 vCPU) | Est. Model RAM Footprint | Spanish / AR Generalization | Labeled Real Data Needed | Hallucination Risk | Commercial License |
|---|---|---|---|---|---|---|
| **Tier 0: Spatial + Viterbi + Accounting Rules** | ~5–20 ms *(unmeasured)* | <20 MB *(unmeasured)* | High for standard AR POS idioms; degrades on exotic layouts | 0 for training; 30–100 real dev receipts for calibration | **Zero** (span copy only) | Own code |
| **Tier 1a: CRF + LightGBM (2D + lexical + arithmetic features)** | ~5–50 ms *(unmeasured)* | <50–100 MB *(unmeasured)* | High (language-agnostic geometry + AR lexical/n-gram features) | ~100–500 real receipts (+ label-free synthetic bootstrap) | **Zero** (span tag + edge link only) | BSD / MIT |
| **Tier 1b: LiLT + MIT Multilingual Encoder (ONNX INT8)** | ~150–600 ms *(unmeasured)* | ~300–600 MB *(unmeasured)* | Strong (`XFUND-es` verified in LiLT paper) | ~500–2,000+ real receipts | **Zero** (token tag + edge head only) | **MIT** (LiLT + `xlm-roberta-base` / `mdeberta-v3-base`) |
| **Tier 1b alt: BROS (ONNX INT8)** | ~100–400 ms *(unmeasured)* | ~200–450 MB *(unmeasured)* | Requires Spanish/multilingual BERT init + fine-tuning | ~500–2,000+ real receipts | **Zero** (token tag + edge head only) | **Apache-2.0** |
| **LayoutLMv3 / LayoutXLM (pretrained)** | ~200–1,500 ms *(unmeasured)* | ~400 MB–1.5 GB *(unmeasured)* | LayoutXLM multilingual; LayoutLMv3 EN-focused | ~500–2,000+ real receipts | Zero | **BLOCKED (CC BY-NC-SA 4.0 weights)** |
| **Tier 2a: Qwen3.5-0.8B (llama.cpp, line-ID GBNF selection)** | ~2–5 s est. vs 6.8–9.2 s free JSON *(free JSON measured)* | ~1.0–2.3 GB *(2.26 GB Q8_0 measured)* | Weak zero-shot; requires SFT on real/unlabeled layouts | ~500–2,000+ paired examples for SFT | **Zero on values** (enum IDs only); role errors still possible | **Apache-2.0** |
| **OCR-free VLMs (GLM-OCR Q4/Q8, Donut, Florence-2)** | 25–93 s *(GLM-OCR measured)* | 2.5–4.3 GB *(GLM-OCR measured)* | GLM-OCR 4/5 E7 desc after cleanup, 1/5 pairs *(measured)* | High for fine-tuning | **High** (free-form autoregressive generation) | Mixed (GLM/Donut/Florence MIT/Apache; Nougat **CC-BY-NC**) |

---

## Pillar 5: Constrained small-LLM fallback (`Qwen3.5-0.8B` / `2B`) — candidate selection vs free-form JSON generation

### How `llama.cpp` JSON Schema -> GBNF constrained decoding works

In `ggml-org/llama.cpp`, structured JSON outputs requested via `response_format: { type: "json_schema", ... }` are compiled into a **GBNF (GGML BNF)** formal grammar by [`common/json-schema-to-grammar.cpp`](https://github.com/ggml-org/llama.cpp/blob/master/common/json-schema-to-grammar.cpp) ([`grammars/README.md`](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)), which masks illegal vocabulary logits token-by-token during sampling:

- **`additionalProperties` defaults to `false`:** Unlike generic JSON Schema (which allows extra keys by default), `llama.cpp` defaults `additionalProperties` to `false` when omitted, keeping generated grammars tighter and preventing stray keys.
- **`enum` enforcement:** Compiles into explicit GBNF literal string alternatives, guaranteeing the decoder can **only** emit a member of the supplied enumeration (or `null` when nullable).
- **`minItems` / `maxItems`:** Compile into bounded GBNF repetition rules (`item{min,max}`), capping runaway loops such as the unwanted trailing `TOTAL` item truncation observed in Tuki's 2026-12-16 paired dev run ([README.md](README.md#L344-L346)).
- **Verified implementation gotchas to test before relying on a schema:**
  - Combining `enum`/`const` with sibling constraints (such as `pattern`) in the same subschema block can cause `enum` isolation/conflict.
  - Using `enum` inside `anyOf`/`oneOf` unions requires explicit testing against the pinned `llama.cpp` build to ensure clean quoting.
  - Very large `maxLength` bounds or deeply nested schemas can inflate grammar compilation time/size.

### Why candidate / span-ID selection strictly dominates free-form JSON generation

In Tuki's 2026-12-16 paired CPU experiment ([README.md](README.md#L324-L346)), asking `Qwen3.5-0.8B Q8_0` to re-emit full JSON strings produced:
- **16,840 output tokens** across 98 dev receipts (~172 tokens/receipt), median **9.18 s/request** (excluding OCR) for the literal schema;
- **10,245 output tokens** (~105 tokens/receipt), median **6.76 s/request** for the shorter items-only schema;
- **12 to 18 fabricated non-null strings** on expected-null fields, plus 2 output truncations from repeated runaway rows.

Switching a Tier 2 fallback from **string transcription** to **span-ID / line-ID selection** changes the contract fundamentally:

1. **Python extracts immutable spans first:** Every logical line `L1..Lm` and every candidate numeric span `N1..Nk` (with its exact printed string preserved in Python memory) is enumerated in the prompt.
2. **Per-request dynamic JSON Schema restricts every pointer to an `enum`:**
   - `desc_lines`: array of `enum(["L1", ..., "Lm"])` (`minItems: 1`, `maxItems: 3`)
   - `qty_id`, `unit_id`, `amt_id`: `enum(["N1", ..., "Nk"]) | null`
   - `total_id`: `enum(["N1", ..., "Nk"]) | null`
   - `items`: `maxItems` bounded by the count of monetary lines in the receipt.
3. **Three direct gains on CPU:**
   - **Zero invented digits or altered descriptions:** It is mathematically impossible for the LLM to emit `"1250,00"` if no observed span `Ni` contains `"1250,00"`, or to silently rewrite `"LCHE ENT 1L"` into `"LECHE ENTERA 1L"`.
   - **Proportional CPU decode speedup:** Because CPU token generation is **memory-bandwidth-bound** (reading model weights once per generated token), emitting compact IDs (`{"d":["L4"],"q":"N1","u":"N2","a":"N3"}` ≈ 15–20 tokens/item instead of 50–80 tokens/item of copied Spanish text + keys) cuts decode tokens—and therefore decode seconds—roughly **2.5×–4×**.
   - **Deterministic accounting verification still governs acceptance:** Even with ID selection, the LLM can still assign the wrong `Ni` to `amt_id` (role confusion). Every Tier 2 selection still passes through Pillar 3's exact-decimal accounting checker, duplicate-span reuse guard, and monotonicity check; failures route to review.

### Quantization tradeoffs (`Q4_K_M` vs `Q8_0`) on CPU

From `ggml-org/llama.cpp`'s quantization documentation (`llama-quantize` / `llama-perplexity`):
- **`Q8_0`** (~8 bits/weight, 32-weight blocks + FP16 scale): near-lossless perplexity vs FP16 (<0.1% delta), ~2× the memory footprint and memory-bandwidth cost of 4-bit K-quants. Tuki measured `Qwen3.5-0.8B Q8_0` at **2.26 GB** model-process peak RSS in Ollama ([ticket-pipeline README](../ticket-pipeline/README.md#L253)).
- **`Q4_K_M`** (~4.5 bits/weight, mixed-precision K-quant superblocks): roughly **half the RAM/bandwidth** of `Q8_0` and faster CPU token/s generation, with a modest perplexity increase that must be verified on dev accuracy (especially on small `<1B` models, which lose quality faster under 4-bit quantization than 7B+ models). Note that during Tuki's earlier check, Ollama published `qwen3.5:0.8b-q8_0` and did **not** publish an official `0.8b-q4_K_M` tag ([ticket-pipeline README](../ticket-pipeline/README.md#L216)); any `Q4_K_M` candidate would require pinning an official verified GGUF or locally quantizing and re-benchmarking against `Q8_0`.

**Strategic verdict on Tier 2:** On a 4 GB RAM VPS, even `Q4_K_M` (~0.6–1.2 GB RSS with KV cache) plus Postgres + OS + resident OCR (~0.7–1.0 GB) leaves tight memory headroom. Tier 2 should therefore be **strictly optional**—invoked only if Tier 0 + Tier 1 CRF/LightGBM leaves a high-value ambiguous tail on real Argentine receipts, and never co-loaded simultaneously with OCR if RAM headroom drops below 1 GB.

---

## Pillar 6: Full-pipeline VPS bottleneck check (OCR runtime, concurrency, and the synthetic data gap)

### 1. PaddleOCR 3.x CPU memory behavior (primary-source verification)

Two widely cited GitHub issues in `PaddlePaddle/PaddleOCR` were verified directly:

- **[`PaddlePaddle/PaddleOCR#15631`](https://github.com/PaddlePaddle/PaddleOCR/issues/15631)** (*"Memory leak when using PaddleOCR 3.0.1/3.0.0 with argument device=cpu"*): Reported monotonically growing RAM per image during CPU batch inference in v3.0.0/3.0.1 (tied to CPU/MKL-DNN inference context caching). **Status: fixed in PaddleOCR `>= 3.0.2`.** Tuki already pins `paddleocr==3.7.0`, `paddlex==3.7.2`, `paddlepaddle==3.3.1` with `enable_mkldnn=False` ([worker.py](../s3-extraction/ocr-worker/worker.py#L21-L39)), so `#15631` does **not** directly affect Tuki's current pinned stack—though a long-run 500-image warm RSS soak test on Linux is still mandatory before declaring zero leak.
- **[`PaddlePaddle/PaddleOCR#17955`](https://github.com/PaddlePaddle/PaddleOCR/issues/17955)** (*"PaddleOCR 3.x CPU inference allocates ~43 GB RAM (OOM kill) with German/Latin model"*): Reported on PaddleOCR 3.x / PaddlePaddle `3.3.1` CPU Docker runs: a 150 DPI A4 scan (`1240 × 1754 px`) used normal memory (~0.8 GiB), whereas a **300 DPI A4 scan (`2480 × 3508 px`, ~8.7 MP)** triggered massive RAM allocation (~43 GB) and an OS OOM kill.
  - **Direct impact on Tuki:** Tuki's `worker.py` currently permits decoded images up to **`20,000,000` pixels** ([worker.py](../s3-extraction/ocr-worker/worker.py#L117)), while `pipeline_worker.py` caps at **`4,000,000` pixels** ([pipeline_worker.py](../s3-extraction/ocr-worker/pipeline_worker.py#L14)). Even a 4 MP tall receipt photo can stress DBNet detection memory if `text_det_limit_side_len` is left high or unbounded. **Actionable guardrail:** Enforce downscaling / explicit `text_det_limit_side_len` capping (e.g., `960–1600 px` depending on receipt aspect ratio, preserving readable thermal font height ~24–36 px) before detection, and test worst-case tall receipt images (e.g., 40-item receipts) inside a Linux cgroup memory limit (`--memory=3g`).

### 2. Warm worker vs cold subprocess and RapidOCR on ONNX Runtime CPU

- **Cold vs warm impact already visible in Tuki's measurements:**
  - Cold subprocess per image ([ocr.py](receipt_lab/ocr.py#L306), `cpu_threads=2`): median **10.989 s/image**, ~691 MiB sampled job RSS on synthetic receipts ([README.md](README.md#L211)).
  - Warm in-process engine ([quality_retry.py](../ticket-pipeline/quality_retry.py#L52-L57), `cpu_threads=4`, `return_word_box=False`): **3.433 s** p50 synthetic and **7.214 s** p50 (11.436 s max) private (`5.980 s` p50 with E2) ([ticket-pipeline README](../ticket-pipeline/README.md#L270-L274)).
  - Switching from cold subprocesses to Tuki's already-prototyped persistent JSON-lines worker ([pipeline_worker.py](../s3-extraction/ocr-worker/pipeline_worker.py#L143-L162)) immediately eliminates ~6–7 s/image of Python import + Paddle weight-load overhead.
- **RapidOCR (`RapidAI/RapidOCR`) primary-source verification (important update):**
  - Contrary to outdated assumptions that RapidOCR only supports PP-OCRv4/v5, primary-source documentation ([RapidOCR Model List](https://rapidai.github.io/RapidOCRDocs/main/model_list/), [RapidAI/RapidOCR](https://github.com/RapidAI/RapidOCR)) confirms that starting in **`RapidOCR v3.9.0`** (June 2026) and unified routing in **`>= 3.10.0`**, **PP-OCRv6** (`tiny`, `small`, `medium`) IS natively supported—in fact `PP-OCRv6 small` became RapidOCR's default model—covering **50 languages including Spanish (`es`) and 46 Latin-script languages**, executing directly on **ONNX Runtime CPU** (as well as OpenVINO, MNN, PaddlePaddle, and PyTorch) without pulling in the heavy `paddlepaddle` + `paddlex` runtime stack.
- **ONNX Runtime CPU memory and threading controls for a 4–8 GB / 2–3 vCPU Linux VPS:**
  From official ONNX Runtime performance documentation ([Threading](https://onnxruntime.ai/docs/performance/tune-performance/threading.html), [Memory](https://onnxruntime.ai/docs/performance/tune-performance/memory.html)):
  - `SessionOptions.intra_op_num_threads = 2` (match VPS vCPU count; default `0` spawns threads per physical core and can oversubscribe shared VPS cores).
  - `SessionOptions.inter_op_num_threads = 1` and `ExecutionMode.ORT_SEQUENTIAL`.
  - `SessionOptions.enable_cpu_mem_arena`: defaults to `True` (faster reuse, but retains high-water-mark peaks across dynamic image shapes). For variable-height thermal receipts, either pass **`RunOptions.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")`** after large/tall receipt runs to return unused arena blocks to the OS, or benchmark `enable_cpu_mem_arena = False` / `enable_mem_pattern = False` (since dynamic receipt heights invalidate static memory patterns).
  - **Linux `glibc` heap fragmentation:** Set **`MALLOC_ARENA_MAX=2`** in the worker environment (or use `mimalloc`), preventing `glibc` from trapping freed multi-threaded tensor buffers across per-thread arenas and causing steady RSS climb in long-lived Linux containers.
  - **Concurrency policy:** Keep OCR worker concurrency strictly at **`1`** (serial Postgres `SKIP LOCKED` queue, matching [ticket-pipeline.md](../../odd/specs/ticket-pipeline.md#L419-L420)); running 2 concurrent OCR workers doubles peak activation RAM on a 4 GB VM for negligible throughput gain on 2 vCPUs.

### 3. The synthetic data gap: why the current 1,000 receipts cannot validate a label-free spatial parser

Direct inspection of [render.py](receipt_lab/render.py#L24-L122), [align.py](receipt_lab/align.py#L24-L36), and [ar_diverse_v1.json](recipes/ar_diverse_v1.json#L1-L29) reveals five structural gaps that make the existing 1,000-receipt corpus unsuitable for validating a real-world spatial parser:

1. **Every numeric field carries an explicit synthetic label prefix:** `render.py` calls `field("CANT", ...)`, `field("CANTIDAD", ...)`, `field("PESO KG", ...)`, `field("PRECIO UNIT", ...)`, `field("UNIT", ...)`, `field("IMPORTE", ...)`, `field("IMP", ...)`, `field("DESCUENTO", ...)`, and `field("TOTAL", ...)` on every layout family (L62, L75–L80, L84–L101). Real Argentine thermal tickets almost never print `"PRECIO UNIT"` or `"IMPORTE"` on every item line. Moreover, `align.py`'s `projection_safe()` (L33) explicitly hardcodes stripping that keyword allowlist.
2. **Zero geometric realism:** Every image is rendered axis-aligned (`0°` rotation) with a single monospace TrueType font on a pure white canvas. The only `altered` variant transforms (L111–L117) are `bottom_crop_85px` and global `ImageEnhance.Contrast` (`0.50` / `0.72`). There is zero rotation, perspective keystone, paper curl, shadow/lighting gradient, background clutter, thermal-head streaking, or folded-crease splitting.
3. **Multi-line item descriptions are excluded:** `ar_diverse_v1.json` L11 marks `multiline` in `unsupported_positive_families`, and `align.py` L69–L70 rejects any field spanning multiple OCR regions (`multi_region_field`). Yet real Argentine receipts routinely wrap long descriptions across two lines and separate `qty x unit` onto a sibling line.
4. **Missing real Argentine receipt structures:** None of the 1,000 receipts include unlabeled 1-line or 2-line `qty x unit` POS formats, right-aligned tabular columns without headers, inline `(21,00)` VAT tags, Ley 27.743 `IVA Contenido` tax blocks, split tenders (`EFECTIVO` + `MERCADO PAGO` + `VUELTO`), item-level `deduct_from_items` discounts, or long receipts (15–45 items).
5. **High duplicate input rate in dev:** The 98 dev receipts represent only 49 purchase groups and 65 distinct OCR texts ([README.md](README.md#L328)), all drawn from a single `qty-first` template family ([ar_diverse_v1.json](recipes/ar_diverse_v1.json#L9)).

**Consequence:** Any model or rule parser evaluated on the current 1,000-receipt corpus will measure **keyword-prefix matching**, not real-world spatial generalization. Building an additive **label-free Argentine thermal receipt generator (`ar_unlabeled_v1`)**—implementing 6–10 unlabeled real Argentine POS idioms (1-line right-aligned, 2-line qty-first, 2-line desc-first, wrapped descriptions, weighted `kg x price`, inline `(21,00)` VAT, Ley 27.743 `IVA Contenido` footer, mixed gross/net discounts, split tenders, 1–40 items) plus realistic OpenCV/Pillow geometric augmentations (rotation `±8°`, mild perspective homography, sinusoidal paper curl, uneven illumination, thermal blur)—is an immediate prerequisite alongside expanding the consented manually annotated real-receipt dev set.

---

## Proposed architecture and staged algorithm design for Tuki Spatial Parser v2

This proposed challenger pipeline stays strictly CPU-native, preserves immutable `line_id`/span provenance for every field, and enforces [EXTRACTOR-CONTRACT.md](../s3-extraction/EXTRACTOR-CONTRACT.md) at every boundary:

```text
Receipt Image (<= 4 MP, EXIF-normalized, long-edge capped)
   |
   +--> E1 Quality/pHash + E3 Offline ARCA QR decode (optional metadata + qr_total_atomic)
   |
   v
Warm CPU OCR Worker (concurrency=1; PP-OCRv6_small via RapidOCR/ONNX or warm PaddleOCR)
   |  Immutable observations: regions[{region_id, text, score, polygon[4][2]}]
   v
Stage A: Polygon Geometry & Column Reconstruction (Deterministic, <5 ms)
   |-- A1. Length-weighted median quad angle -> deskewed (u, v) frame
   |-- A2. Local-slope horizontal neighbor chaining -> logical printed lines L1..LT
   |-- A3. Body-zone right-edge (u_max) KDE/DBSCAN clustering -> numeric column anchors
   v
Stage B: Zone Segmentation & Multi-Line Item Assembly (<15 ms)
   |-- B1. Typed span tokenizer (AR money, signed money, qty, multiplier, VAT tag, keywords)
   |-- B2. Unary/pairwise scorer:
   |         Tier 0: Hand-calibrated feature weights (zero training data required)
   |         Tier 1: Learned Linear-Chain CRF + LightGBM edge classifier (same interface)
   |-- B3. Constrained Viterbi beam search (top-K hypotheses, monotonic zones, 4 item idioms)
   v
Stage C: Exact-Decimal Accounting & Calibrated Abstention Gate (<2 ms)
   |-- C1. Exact Decimal/integer atomic conversion at trusted currency/scale
   |-- C2. Evidence-backed discount accounting (deduct_from_items / already_in_items /
   |       informational / unknown) -- never inferred solely to balance totals
   |-- C3. Exact reconciliation: sum(items) - sum(deduct_from_items) == total == qr_total?
   |-- C4. Multi-gate check: geometry + zone clarity + 0 orphan money + OCR score + beam margin
   |
   +--> PASS (all hard gates + calibrated risk <= target): Emit ExtractedReceipt (v2)
   |
   +--> AMBIGUOUS (only if Tier 2 enabled & RAM allows):
   |       Constrained llama.cpp Line-ID/Span-ID Selection (GBNF enum + maxItems)
   |       --> Re-run Stage C exact checks (never bypass C2/C3!)
   |
   +--> FAIL / UNKNOWN / MISMATCH: Route to Review / Rejected (never fabricate)
```

### Concrete algorithmic details for Stages A–C

1. **Stage A (Polygon -> Logical Lines):**
   - Preserve exact mapping `logical_line_k -> [(region_id, char_start, char_end, polygon, score), ...]`. Never mutate raw OCR strings.
   - Normalize `u_norm = (u - u_p05) / max(1, u_p95 - u_p05)` using body lines so header logos or wide footers do not distort column coordinates.
   - Compute per-line geometric summary: `u_min_norm`, `u_max_norm`, `h_rel = h / h_median`, `dv_prev = (v_mid[t] - v_mid[t-1]) / h_median`, `dv_next`, and `aligns_right_col = |u_max_norm - col_right_peak| <= 0.05`.
2. **Stage B (Tokenizer + Viterbi Beam Assembler):**
   - Tokenize each logical line into typed spans **before** parsing:
     - First mask out **non-monetary numeric traps**: parenthesized VAT rates `\(\s*\d{1,2}[,.]\d{2}\s*%?\s*\)`, dates (`DD/MM/YY[YY]`), times (`HH:MM[:SS]`), CUIT/EAN/barcodes (`>= 8` contiguous digits), and pack sizes (`\d+(?:[.,]\d+)?\s*(?:ML|CC|GR|G|KG|L|LT|CM|M|UN)\b` when not adjacent to a multiplier price).
     - Extract typed candidates: `MONEY` (with explicit decimal delimiter and optional sign), `MULTIPLIER_PAIR` (`qty [unit] (x|X|×|*|@) [$] unit_price`), `QTY_ONLY`, `DISCOUNT_KW`, `TOTAL_KW`, `SUBTOTAL_KW`, `TAX_INFO_KW` (`IVA CONTENIDO`, `TRANSPARENCIA FISCAL`, `LEY 27`, `IVA 21`, `NETO GRAVADO`), `TENDER_KW`, `HEADER_KW` (`CUIT`, `FACTURA`, `TICKET`, `P.V.`, `FECHA`), `FOOTER_KW` (`CAE`, `CAEA`, `VTO`).
   - Run top-$K$ (`K = 5`) Viterbi decoding over the 14-state transition lattice from Pillar 2. Every emitted item carries exact `source_spans` for `description`, `quantity`, `unit_price`, and `line_amount` (never guessing `quantity = 1` or `unit_price = line_amount` unless explicitly printed—preserving literal nulls per `LiteralReceipt` / `EXTRACTOR-CONTRACT.md` separation).
3. **Stage C (Exact Accounting & Hypothesis Ranking):**
   - Score each of the $K$ structurally valid hypotheses strictly with exact `Decimal` / `int` arithmetic:
     - Check whether `qty * unit_price` is within `max(1 atomic, 0.5% package-rounding diagnostic)` of `line_amount` (diagnostic score only).
     - Check exact closure `sum(lineTotalAtomic) - sum(deduct_from_items) == totalAtomic`.
     - **Tie-breaker safety:** If the top-1 hypothesis fails exact closure, only promote a lower-ranked beam hypothesis if its transition/emission score is within a narrow structural margin AND its discount/zone classifications are independently supported by text/layout cues. If two structurally distinct hypotheses both close with different item lists, emit `status = review` (`ambiguous_reconciliation`).

---

## Failure modes, anti-patterns, and honesty boundaries

### Anti-patterns to explicitly avoid

| Anti-pattern | Why it fails on real Argentine receipts | Required guardrail |
|---|---|---|
| **Evaluating on label-prefixed synthetic receipts (`CANT`/`IMPORTE`)** | Overstates spatial parser accuracy wildly; hides real column/zone ambiguity. | Keep current 1,000-receipt corpus as a regression floor only; evaluate spatial parsers on `ar_unlabeled_v1` + real annotated receipts. |
| **Unconstrained subset-sum to force `total` closure** | Finds accidental matches using tenders, subtotals, or `IVA Contenido`; hides missed items. | Only evaluate arithmetic closure on zone-monotonic, coverage-complete parses. |
| **Inferring discount `accounting` from whichever value balances** | Violates `EXTRACTOR-CONTRACT.md` L65; turns missed items into fake discounts or hides double-deductions. | Require textual/spatial evidence; default ambiguous discounts to `unknown` -> review. |
| **Overwriting printed `unitPrice` or `lineTotal` to satisfy `qty * unit == lineTotal`** | Violates `EXTRACTOR-CONTRACT.md` L51, L90, L98 on legitimate package-level rounding. | Treat multiplication strictly as a read-only diagnostic signal. |
| **Using `LayoutLMv3`, `LayoutXLM`, or `Nougat` pretrained weights** | Pretrained weights carry **CC BY-NC-SA 4.0 / CC-BY-NC 4.0** non-commercial licenses. | Restrict ML candidates to MIT/Apache/BSD models (`CRFsuite`, `LightGBM`, `LiLT` + `xlm-roberta-base`/`mdeberta-v3-base`, `BROS`, `Qwen3.5`). |
| **Co-loading OCR + LLM or running concurrency > 1 on a 4 GB VM** | Risks OOM kills (`GLM-OCR` alone hit 3.4–4.3 GB family RSS; `Qwen3.5-0.8B Q8_0` hit 2.26 GB model RSS). | Serialize jobs (`concurrency=1`), cap input pixels (`<= 4 MP`), and keep Tier 2 strictly separate or disabled on 4 GB VMs. |
| **Trusting uncalibrated heuristic scores or neural softmax maxima** | Modern models and ad-hoc weights are systematically overconfident ([arXiv:1706.04599](https://arxiv.org/abs/1706.04599)). | Calibrate thresholds on held-out real dev receipts via risk-coverage curves; track **false-accepted monetary error rate** as the primary metric. |

### Unverified claims (explicit honesty boundaries)

The following items are **not verified** by this document and must be measured empirically before production decisions:

1. **Exact RapidOCR + `PP-OCRv6_small` ONNX Runtime CPU latency, peak RSS, and character parity vs `PaddleOCR 3.7.0`** on Tuki's target Linux 2–3 vCPU / 4–8 GB VPS (including long 40+ item receipts and multi-hundred-image soak stability).
2. **Real-world Tier 0 coverage and precision on Argentine receipts:** Only 3 complete private Argentine annotations (5 items) were evaluated in Tuki's prior spike ([ticket-pipeline README](../ticket-pipeline/README.md#L147)); real-world Tier 0 pass rate vs Tier 1 CRF/LightGBM uplift is unknown until a larger consented real-receipt dev set exists.
3. **40+ item thermal receipt behavior:** Neither detection memory scaling (`#17955` risk on very tall aspect ratios) nor spatial column drift across long 40-item receipts has been tested in Tuki ([ASSUMPTIONS.md](../ticket-pipeline/ASSUMPTIONS.md#L19)).
4. **Tier 2 candidate-selection accuracy for untuned vs fine-tuned `Qwen3.5-0.8B` (`Q8_0` vs `Q4_K_M`):** Faster decode from shorter enum outputs is a structural consequence of memory-bandwidth-bound decoding, but exact role-assignment accuracy on ambiguous Argentine receipts remains unmeasured.
5. **PII bounding-box redaction completeness and legal compliance (Ley 25.326):** Out of scope for this spatial-parsing research; existing privacy/legal gates remain open ([ticket-pipeline.md](../../odd/specs/ticket-pipeline.md#L506)).

---

## Bounded experiment roadmap

All experiments below stay inside isolated spike directories, **never touch the frozen 101-receipt synthetic test split** (`ar_core` + `ar_diverse_v1`), preserve immutable OCR provenance, and keep private receipts strictly outside Git:

1. **Step 1 — OCR Runtime & Memory Benchmark (1–2 days, Linux container capped at 4 GB RAM / 2 vCPU):**
   - Benchmark warm `pipeline_worker.py` (`PaddleOCR 3.7.0`, `enable_mkldnn=False`, pixel cap `<= 4 MP` / `limit_side_len`) against **`RapidOCR >= 3.10`** (`PP-OCRv6_small`, `ONNX Runtime CPU`, `intra_op_num_threads=2`, `memory.enable_memory_arena_shrinkage="cpu:0"`, `MALLOC_ARENA_MAX=2`) over a 100-image synthetic soak (including tall 40-item synthetic images) + consented local private receipts.
   - *Gate:* Verify text/polygon parity on Spanish receipts, steady-state RSS well below 1.0–1.2 GB with zero leak over 100+ sequential images, and p50 latency well under 5–8 s/image on 2 vCPU.
2. **Step 2 — Label-Free Synthetic Generator (`ar_unlabeled_v1`) + Expanded Real Dev Set:**
   - Add an isolated additive recipe `ar_unlabeled_v1` (zero modification to frozen `ar_core` / `ar_diverse_v1` exports) covering unlabeled 1-line, 2-line qty-first, 2-line desc-first, wrapped description, weighted `kg x price`, inline `(21,00)` VAT, Ley 27.743 `IVA Contenido`, gross/net/informational discounts, split tenders, 1–40 items, and geometric distortions (rotation `±8°`, keystone warp, paper curl, thermal fade).
   - Expand the consented manually annotated real Argentine receipt dev set outside Git to at least **30–50 diverse receipts** (supermarkets, almacenes, farmacias, kioscos, bakeries; clean and skewed/wrinkled) with `EXTRACTOR-CONTRACT.md` rev. 2 truth labels, grouped by merchant/capture session.
3. **Step 3 — Tier 0 Spatial + Viterbi + Accounting Parser Prototype & Error Taxonomy:**
   - Implement Stages A–C as pure, deterministic Python (`Decimal` exact math, zero ML dependencies) consuming raw `regions[{text, score, polygon}]`.
   - Measure on `ar_unlabeled_v1` dev AND the real Argentine dev set: **false-accepted monetary error rate** (must approach 0%), accepted coverage (%), item exact-pair F1, discount accounting accuracy, and CPU latency (ms). Categorize every abstained or failed receipt into geometric vs tokenization vs zone/grouping vs OCR-error buckets.
4. **Step 4 — Tier 1 Discriminative ML (CRF + LightGBM) Only If Tier 0 Leaves Significant Unresolved Coverage:**
   - If Tier 0 achieves near-zero false accepts at high coverage (e.g., >=85–90% of legible real receipts), ship/harden Tier 0 first.
   - If real-receipt layout diversity leaves a large abstention tail (e.g., >15–25%), train a **Linear-Chain CRF + LightGBM pairwise edge classifier** over Stage A/B features using `ar_unlabeled_v1` + cross-validated real dev receipts (merchant-grouped splits), calibrate probabilities with temperature scaling on out-of-fold predictions, and compare risk-coverage curves strictly against Tier 0 on the exact same real dev set.
   - Only consider **LiLT + MIT multilingual encoder (ONNX INT8)** if CRF + LightGBM saturates on lexical-semantic ambiguity and labeled real data reaches 500+ receipts.
5. **Step 5 — Optional Tier 2 Constrained Line-ID Selection (`Qwen3.5-0.8B`) Benchmark (Conditional):**
   - Only run if Tier 0 + Tier 1 still leaves high-value ambiguous receipts AND a 4–8 GB VPS RAM budget can safely isolate the LLM process.
   - Compare GBNF **span-ID enum selection** vs the 2026-12-16 free-form JSON baseline on `ar_unlabeled_v1` dev and real dev residuals, logging latency, output tokens, peak RAM, and post-Stage-C false-accept rate. Freeze the winning stack *before* any single predeclared held-out test evaluation.

---

## Primary sources cited

### External primary sources
- **PaddleOCR (`sorted_boxes`, CPU memory issues):** [PaddlePaddle/PaddleOCR repository](https://github.com/PaddlePaddle/PaddleOCR); [Issue #15631 (CPU memory leak in 3.0.0/3.0.1, fixed >= 3.0.2)](https://github.com/PaddlePaddle/PaddleOCR/issues/15631); [Issue #17955 (3.x CPU ~43 GB OOM on 300 DPI German/Latin scan)](https://github.com/PaddlePaddle/PaddleOCR/issues/17955); [PP-OCRv6 overview](https://www.paddleocr.ai/main/en/version3.x/algorithm/PP-OCRv6/PP-OCRv6.html).
- **RapidOCR & ONNX Runtime:** [RapidAI/RapidOCR repository](https://github.com/RapidAI/RapidOCR); [RapidOCR Model List (PP-OCRv5/v6 multilingual support)](https://rapidai.github.io/RapidOCRDocs/main/model_list/); [ONNX Runtime Threading Tuning](https://onnxruntime.ai/docs/performance/tune-performance/threading.html); [ONNX Runtime Memory Tuning](https://onnxruntime.ai/docs/performance/tune-performance/memory.html).
- **Spatial geometry & reading order:** G. Nagy & S. C. Seth, *"Hierarchical representation of optically scanned documents"*, ICPR 1984, pp. 347–349; J. Ha, R. M. Haralick & I. T. Phillips, *"Recursive X-Y cut using bounding boxes of connected components"*, ICDAR 1995, Vol. 2, pp. 952–955; S. Liu, Y. Li & J. Wei, *"XY-Cut++: Advanced Layout Ordering via Hierarchical Mask Mechanism on a Novel Benchmark"*, [arXiv:2504.10258](https://arxiv.org/abs/2504.10258) (2025); Z. Wang et al., *"LayoutReader: Pre-training of Text and Layout for Reading Order Detection"*, EMNLP 2021, [arXiv:2108.11591](https://arxiv.org/abs/2108.11591); [mindee/doctr (`DocumentBuilder`)](https://github.com/mindee/doctr); [docling-project/docling (`ReadingOrderPredictor`)](https://github.com/docling-project/docling) and technical report [arXiv:2501.17887](https://arxiv.org/abs/2501.17887) (2025).
- **Receipt/invoice benchmarks & Argentine fiscal norms:** S. Park et al., *"CORD: A Consolidated Receipt Dataset for Post-OCR Parsing"*, NeurIPS 2019 Document Intelligence Workshop, [OpenReview](https://openreview.net/forum?id=SJl3z659UH) & [clovaai/cord](https://github.com/clovaai/cord); Z. Huang et al., *"ICDAR2019 Competition on Scanned Receipt OCR and Information Extraction"* (SROIE), [arXiv:2103.10213](https://arxiv.org/abs/2103.10213); Š. Šimsa et al., *"DocILE Benchmark for Document Information Localization and Extraction"*, ICDAR 2023, [arXiv:2302.05658](https://arxiv.org/abs/2302.05658); ARCA **Resolución General 5614/2024** (Boletín Oficial, 2024-12-13, regulating Title VII / Art. 99 of **Ley 27.743**, *Régimen de Transparencia Fiscal al Consumidor*); [ARCA QR Official Specification PDF](https://www.arca.gob.ar/fe/qr/documentos/QRespecificaciones.pdf).
- **Discriminative ML, layout encoders, graph IE, and VLMs:** [chokkan/crfsuite](https://github.com/chokkan/crfsuite) (BSD/MIT) & [TeamHG-Memex/sklearn-crfsuite](https://github.com/TeamHG-Memex/sklearn-crfsuite) (MIT); G. Ke et al., *"LightGBM: A Highly Efficient Gradient Boosting Decision Tree"*, NeurIPS 2017, [microsoft/LightGBM](https://github.com/microsoft/LightGBM) (MIT); J. Wang et al., *"LiLT: A Simple yet Effective Language-Independent Layout Transformer for Structured Document Understanding"*, ACL 2022, [arXiv:2202.13669](https://arxiv.org/abs/2202.13669) & [jpWang/LiLT](https://github.com/jpWang/LiLT) (MIT); [FacebookAI/xlm-roberta-base](https://huggingface.co/FacebookAI/xlm-roberta-base) (MIT); [microsoft/mdeberta-v3-base](https://huggingface.co/microsoft/mdeberta-v3-base) (MIT); T. Hong et al., *"BROS: A Pre-trained Language Model Focusing on Text and Layout for Better Key Information Extraction from Documents"*, AAAI 2022, [arXiv:2108.04539](https://arxiv.org/abs/2108.04539) & [clovaai/bros](https://github.com/clovaai/bros) (Apache-2.0); Y. Huang et al., *"LayoutLMv3"*, ACM MM 2022, [arXiv:2204.08387](https://arxiv.org/abs/2204.08387) (CC BY-NC-SA 4.0 weights); Y. Xu et al., *"LayoutXLM"*, [arXiv:2104.08836](https://arxiv.org/abs/2104.08836) (CC BY-NC-SA 4.0 weights); W. Hwang et al., *"SPADE: Spatial Dependency Parsing for Semi-Structured Document Information Extraction"*, Findings of ACL 2021, [arXiv:2005.00642](https://arxiv.org/abs/2005.00642); W. Yu et al., *"PICK"*, ICPR 2020, [arXiv:2004.07464](https://arxiv.org/abs/2004.07464); Y. Qian et al., *"GraphIE"*, NAACL 2019, [N19-1082](https://aclanthology.org/N19-1082/); Z. Wang et al., *"DocStruct"*, Findings of EMNLP 2020, [arXiv:2010.11685](https://arxiv.org/abs/2010.11685); R. B. Palm et al., *"CloudScan"*, ICDAR 2017, [arXiv:1708.07403](https://arxiv.org/abs/1708.07403); X. Zhao et al., *"CUTIE"*, [arXiv:1903.12363](https://arxiv.org/abs/1903.12363); G. Kim et al., *"Donut: OCR-free Document Understanding Transformer"*, ECCV 2022, [arXiv:2111.15664](https://arxiv.org/abs/2111.15664) & [clovaai/donut](https://github.com/clovaai/donut) (MIT); L. Blecher et al., *"Nougat"*, [arXiv:2308.13418](https://arxiv.org/abs/2308.13418) (CC-BY-NC weights); B. Xiao et al., *"Florence-2"*, [arXiv:2311.06242](https://arxiv.org/abs/2311.06242) (MIT).
- **Calibration, selective prediction & constrained LLM decoding:** C. Guo et al., *"On Calibration of Modern Neural Networks"*, ICML 2017, [arXiv:1706.04599](https://arxiv.org/abs/1706.04599); Y. Geifman & R. El-Yaniv, *"Selective Classification for Deep Neural Networks"*, NeurIPS 2017, [arXiv:1705.08500](https://arxiv.org/abs/1705.08500); [`ggml-org/llama.cpp` JSON Schema to GBNF converter](https://github.com/ggml-org/llama.cpp/blob/master/common/json-schema-to-grammar.cpp) & [GBNF grammar guide](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md).

### Local repository sources verified
- [TRAINING-SEMANTICS-RESEARCH.md](../qwen-text/TRAINING-SEMANTICS-RESEARCH.md)
- [EXTRACTOR-CONTRACT.md](../s3-extraction/EXTRACTOR-CONTRACT.md)
- [receipt_parser.py](../s3-extraction/demo/receipt_parser.py)
- [worker.py](../s3-extraction/ocr-worker/worker.py), [pipeline_worker.py](../s3-extraction/ocr-worker/pipeline_worker.py), [assets.py](../s3-extraction/ocr-worker/assets.py), [models.json](../s3-extraction/ocr-worker/models.json)
- [ticket-pipeline README.md](../ticket-pipeline/README.md), [ASSUMPTIONS.md](../ticket-pipeline/ASSUMPTIONS.md), [measurements.json](../ticket-pipeline/measurements.json), [quality_retry.py](../ticket-pipeline/quality_retry.py)
- [odd/specs/ticket-pipeline.md](../../odd/specs/ticket-pipeline.md)
- [receipt-corpus README.md](README.md), [render.py](receipt_lab/render.py), [align.py](receipt_lab/align.py), [ocr.py](receipt_lab/ocr.py), [ar_diverse_v1.json](recipes/ar_diverse_v1.json), [paired.py](cloud/paired.py)
