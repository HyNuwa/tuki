"""Tier 0 deterministic spatial + Viterbi + exact-decimal receipt parser.

Consumes raw OCR regions ({text, score, polygon[4][2]}) without relying on explicit
synthetic field prefixes, preserves immutable provenance, and enforces EXTRACTOR-CONTRACT.md
revision 2 non-fabrication and exact integer-atomic accounting rules.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import re
import statistics


# Non-monetary numeric traps masked before monetary/quantity tokenization.
_VAT_TAG_RE = re.compile(r"\(\s*\d{1,2}[,.]\d{2}\s*%?\s*\)")
_TRAILING_VAT_RE = re.compile(r"\s*\(\s*\d{1,2}[,.]\d{2}\s*%?\s*\)\s*$")
_DATE_RE = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_CUIT_RE = re.compile(r"\b\d{2}-\d{7,8}-\d\b")
_INVOICE_NO_RE = re.compile(r"\b\d{4,5}-\d{7,8}\b")
_LONG_CODE_RE = re.compile(r"\b\d{8,}\b")
_PACK_MULTI_RE = re.compile(r"\b\d+\s*[xX×]\s*\d+(?:[.,]\d+)?\s*(?:G|GR|ML|CC|M|CM|KG|KGS|L|LT|UN)\b", re.I)
_PACK_X_RE = re.compile(r"(?<=[A-Za-zÁÉÍÓÚÑáéíóúñ]\s)[xX×]\s*\d+\b(?![.,]\d)")
_FLOUR_GRADE_RE = re.compile(r"(?<=\s)0000?(?=\s|$)")

# Strict Argentine & comma-thousands two-decimal monetary token (never invents missing decimals).
_MONEY_BODY = r"(?:(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}|(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})"
# Unit prices on Hasar/Epson fiscal printers often carry 4 decimals (e.g., 4492,1900);
# _parse_money_atomic still enforces exact integer representation at `scale` without truncation.
_UNIT_MONEY_BODY = r"(?:(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}(?:\d{2})?|(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?:\d{2})?)"
_MONEY_RE = re.compile(
    rf"(?<![\w.,-])([-+]?)\s*(?:\$\s*)?([-+]?)\s*({_MONEY_BODY})(\s*-)?(?![\w.,])"
)
_AMBIGUOUS_INT_RE = re.compile(r"^\s*[-+]?\$?\s*\d{4,7}\s*$")
_MULTIPLIER_RE = re.compile(
    rf"(?<![\w.,-])(\d+(?:[.,]\d{{1,4}})?)\s*(?:(?:KG|KGS|GR|G|UN|UNI|LT|L)\b|U\.(?!\w)|\bU\b|\(\d{{1,2}}\)|（\d{{1,2}}）)?\s*[xX×*@/]\s*\$?\s*({_UNIT_MONEY_BODY})(?![\w.,])",
    re.I,
)
_LEAD_QTY_RE = re.compile(r"^\s*(\d+(?:[.,]\d{1,3})?)\s+(?=\S)")
_PACK_UNIT_RE = re.compile(
    r"(?<![\w.,-])\d+(?:[.,]\d+)?\s*(?:ML|CC|GRS|GRM|GR|G|KGS|KGM|KG|LTRS|LTR|LTS|LT|L|CL|DL|MG|CM|MM|OZ|M|UN)\b",
    re.I,
)
_TRAILING_CURR_RE = re.compile(r"\b(?:EUR|USD|ARS|MXN|CLP|COP|PEN|UYU|BRL|GBP|CHF)\b", re.I)
_AMBIGUOUS_HDR_ID_RE = re.compile(
    r"\b(?:OP|CIF|NIF|TEL|FAX|CAJA|CAIXA|SUP|NRO|TICKET|FACTURA|TERMINAL|COMERCIO|LOTE|CUPON|AUT|SUC|TIENDA|CAJERO)\b",
    re.I,
)
_SEP_LINE_RE = re.compile(r"^[\s\-_=*.~#+]{4,}$")

# Fiscal, zone, discount, and payment lexemes (Argentine primary + ES/FR/LATAM/EN receipts).
_PAYMENT_ONLY_RE = re.compile(
    r"\b(COMPROBANTE\s+DE\s+PAGO|NO\s+ES\s+COMPRA|NO\s+VALIDO\s+COMO\s+FACTURA|OPERACION\s+APROBADA)\b",
    re.I,
)
_COL_HEADER_WORDS_RE = re.compile(
    r"\b(CANT(?:IDAD)?|UNDS?\.?|UNID(?:ADES)?|QTY|QTE|DESC(?:RIPCION)?|DETALLE|ARTICULO|ITEM|"
    r"P\.?\s*UNIT(?:ARIO)?|PRECIO|PRICE|PRIX|IMPORTE|AMOUNT|TOTAL)\b",
    re.I,
)
_HEADER_KW_RE = re.compile(
    r"(?:\b(?:CUIT|CUIL|CIF|NIF|SIRET|RUC|RFC|RUT|NUM\.?\s*TVA|N°\s*TVA|RESPONSABLE\s+INSCRIPTO|"
    r"RESP\.?\s*INSCRIPTO|MONOTRIBUTO|ING\.?\s*BRUTOS|INICIO\s+ACT|TIQUE\s+FACTURA|TICKET\s+FACTURA|"
    r"FACTURA\s+[ABC]\b|FAC\.?\s*ELEC|PTO\.?\s*VTA|CONSUMIDOR\s+FINAL|FECHA\b|HORA\b|SUPERMERCADO|"
    r"AUTOSERVICIO|ALMACEN|MERCADO\s+BARRIAL|SIMULACION)\b|\b(?:S\.A\.|S\.R\.L\.)(?![A-Za-z]))",
    re.I,
)
_TAX_INFO_RE = re.compile(
    r"(?:\b(?:TRANSPARENCIA\s+FISCAL|LEY\s+27\.?743|IVA\s+CONTENIDO|OTROS\s+IMP|"
    r"IMPUESTOS\s+NACIONALES|NETO\s+GRAVADO|IVA\s+21|IVA\s+10[,.]5|PERCEPCION|"
    r"TOTAL\s+SIN\s+IVA|TOTAL\s+NETO\s+GRAVADO|BASE\s+IMPONIBLE|BASE\s+IMPOSABLE|"
    r"SALES\s+TAX|IGV|ITBIS)\b|IVA\s*\(\d+\)|(?<!NUM\s)(?<!N°\s)\bTVA\b)",
    re.I,
)
_SUBTOTAL_RE = re.compile(r"\b(SUB\s*-?\s*TOT(?:AL|\.)?|TOTAL\s+BRUTO)\b", re.I)
_TOTAL_EXCL_RE = re.compile(
    r"\b(SUB\s*-?\s*TOT(?:AL|\.)?|TOTAL\s+(?:AHORRO|DESCUENTO|DESCUENTOS|UNIDADES|BULTOS|ARTICULOS|ITEMS|IVA|SIN\s+IVA|NETO\s+GRAVADO|BASE))\b",
    re.I,
)
_TOTAL_RE = re.compile(
    r"(?:^|\b)(TOTAL(?:\s+A\s+PAGAR|\s+GENERAL|\s+NETO|\s+TTC)?|IMPORTE\s+TOTAL|IMPORTE\s+A\s+PAGAR|"
    r"NET\s+[AÀ]\s+PAYER|GRAND\s+TOTAL|BALANCE\s+DUE|AMOUNT\s+DUE)\b",
    re.I,
)
_TENDER_RE = re.compile(
    r"\b(EFECTIVO|EFVO|EFECTIU|DEVOLUCI[OÓ]|ESP[EÈ]CES|CARTE\s+BANCAIRE|CASH|CHANGE|"
    r"TARJETA|T\.?\s*DEBITO|T\.?\s*CREDITO|DEBITO|CREDITO|VISA|MASTER(?:CARD)?|MAESTRO|CABAL|AMEX|"
    r"MERCADO\s+PAGO|MP\s+QR|MODO|TRANSFERENCIA|CUENTA\s+DNI|BILLETERA|SU\s+PAGO|PAGADO|"
    r"VUELTO|CAMBIO|CUOTAS)\b",
    re.I,
)
_DISC_INCLUDED_RE = re.compile(r"\b(YA\s+INCLUIDO|INCLUIDO\s+EN\s+(?:PRECIO|ITEM)|INCL\.?\s*EN)\b", re.I)
_DISC_INFO_RE = re.compile(
    r"\b(USTED\s+AHORRO|UD\.?\s+AHORRO|SU\s+AHORRO|TOTAL\s+AHORRO|TOT\.?\s*AHORRO|AHORRO\s+TOTAL|"
    r"TOTAL\s+DESCUENTOS?|TOTAL\s+BONIF(?:ICACIONES)?)\b",
    re.I,
)
_DISC_SUMMARY_LABEL_RE = re.compile(
    r"\b(PROMOCIONES\s*:?\s*Y\s+OFERTAS|DESCUENTOS\s+POR\s+PROMOCIONES|RESUMEN\s+DE\s+(?:DESCUENTOS|PROMOCIONES))\b",
    re.I,
)
_DISC_KW_RE = re.compile(
    r"(?:^\s*DESC\.?\b|\bDESC\.?\s+(?:\d+%?|PROMO|CLUB|SOCIO|EFVO|TARJ|BANC|GENERAL|ESPECIAL)\b|"
    r"\b\d+\s*%?\s*OFF\b|"
    r"\b(?:BONIF(?:ICACION)?|DESCUENTO|DTOS?\.?|AHORRO|PROMO(?:CION|CIONES)?|REBAJA|2X1|3X2|2DA\s+UN)\b)",
    re.I,
)
_FOOTER_RE = re.compile(
    r"\b(C\.?A\.?E\.?A?|VTO\.?\s*:?|GRACIAS\s+POR|MUCHAS\s+GRACIAS|MERCI\s+BEAUCOUP|THANK\s+YOU|"
    r"CONSERVE\s+SU|DEFENSA\s+AL\s+CONSUMIDOR|SIN\s+VALOR\s+FISCAL|DOCUMENTO\s+NO\s+VALIDO)\b",
    re.I,
)

# Monotonic receipt-zone states (strict DAG: post-TOTAL states never cycle back into pre-TOTAL or TOTAL).
STATES = (
    "HEADER",
    "COL_HEADER",
    "ITEM_FULL",
    "ITEM_QTY_LEAD",
    "ITEM_DESC_LEAD",
    "ITEM_DESC_CONT",
    "ITEM_DETAIL_TRAIL",
    "ITEM_DISC",
    "BODY_NOISE",
    "SUBTOTAL",
    "RECEIPT_DISC",
    "TAX_INFO",
    "INFO_DISC",
    "TOTAL",
    "TENDER",
    "POST_TAX_INFO",
    "POST_INFO_DISC",
    "FOOTER",
)

_NEG_INF = -1e9


def _parse_money_atomic(raw: str, scale: int = 2) -> int | None:
    cleaned = raw.strip()
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            normalized = cleaned.replace(".", "").replace(",", ".")
        else:
            normalized = cleaned.replace(",", "")
    elif "," in cleaned:
        normalized = cleaned.replace(",", ".")
    else:
        normalized = cleaned
    try:
        dec = Decimal(normalized)
    except InvalidOperation:
        return None
    if dec < 0:
        return None
    factor = Decimal(10) ** scale
    scaled = dec * factor
    if scaled != scaled.to_integral_value():
        return None
    return int(scaled)


def _canonical_qty(raw: str) -> str | None:
    normalized = raw.strip().replace(",", ".")
    try:
        dec = Decimal(normalized)
    except InvalidOperation:
        return None
    if dec <= 0:
        return None
    text = format(dec.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _weighted_median(values, weights):
    pairs = sorted(zip(values, weights), key=lambda pair: pair[0])
    total = sum(w for _, w in pairs)
    if total <= 0:
        return 0.0
    acc = 0.0
    for val, w in pairs:
        acc += w
        if acc >= total / 2.0:
            return val
    return pairs[-1][0]


def _order_quad(polygon):
    pts = [(float(p[0]), float(p[1])) for p in polygon]
    by_y = sorted(pts, key=lambda p: (p[1], p[0]))
    top = sorted(by_y[:2], key=lambda p: p[0])
    bot = sorted(by_y[2:], key=lambda p: p[0])
    return top[0], top[1], bot[1], bot[0]  # tl, tr, br, bl


def _deskew_regions(regions):
    """Stage A1: estimate global baseline angle from 4-point quads and rotate into (u, v)."""
    prepared = []
    angles, weights = [], []
    all_x, all_y = [], []

    for idx, reg in enumerate(regions):
        text = str(reg.get("text", "")).strip()
        poly = reg.get("polygon") or reg.get("box")
        if not text or not poly or len(poly) != 4:
            continue
        score = float(reg.get("score", 1.0))
        tl, tr, br, bl = _order_quad(poly)
        w_top = math.hypot(tr[0] - tl[0], tr[1] - tl[1])
        w_bot = math.hypot(br[0] - bl[0], br[1] - bl[1])
        h_left = math.hypot(bl[0] - tl[0], bl[1] - tl[1])
        h_right = math.hypot(br[0] - tr[0], br[1] - tr[1])
        w = max(1.0, (w_top + w_bot) / 2.0)
        h = max(1.0, (h_left + h_right) / 2.0)

        ang_top = math.atan2(tr[1] - tl[1], tr[0] - tl[0])
        ang_bot = math.atan2(br[1] - bl[1], br[0] - bl[0])
        local_rad = (ang_top + ang_bot) / 2.0
        local_deg = math.degrees(local_rad)

        if w / h >= 1.8 and w >= 24.0 and abs(local_deg) <= 45.0:
            angles.append(local_rad)
            weights.append(w)

        for x, y in (tl, tr, br, bl):
            all_x.append(x)
            all_y.append(y)

        prepared.append(
            {
                "region_id": str(reg.get("line_id") or f"r{idx}"),
                "text": text,
                "score": score,
                "quad": (tl, tr, br, bl),
                "raw_w": w,
                "raw_h": h,
                "local_rad": local_rad,
            }
        )

    if not prepared:
        return [], {"angleDeg": 0.0, "angleDispersionDeg": 0.0, "regionCount": 0}

    theta = _weighted_median(angles, weights) if angles else 0.0
    dispersion_deg = (
        _weighted_median([abs(math.degrees(a - theta)) for a in angles], weights) if len(angles) >= 2 else 0.0
    )

    cx = (min(all_x) + max(all_x)) / 2.0
    cy = (min(all_y) + max(all_y)) / 2.0
    cos_t = math.cos(-theta)
    sin_t = math.sin(-theta)

    deskewed = []
    for item in prepared:
        rot_pts = []
        for x, y in item["quad"]:
            dx, dy = x - cx, y - cy
            u = cx + dx * cos_t - dy * sin_t
            v = cy + dx * sin_t + dy * cos_t
            rot_pts.append((u, v))
        us = [p[0] for p in rot_pts]
        vs = [p[1] for p in rot_pts]
        u_min, u_max = min(us), max(us)
        v_min, v_max = min(vs), max(vs)
        residual_rad = item["local_rad"] - theta
        # Clamp residual slope to realistic paper curl bounds (±12 deg).
        residual_slope = math.tan(max(-0.21, min(0.21, residual_rad))) if item["raw_w"] / item["raw_h"] >= 2.0 else None
        deskewed.append(
            {
                "region_id": item["region_id"],
                "text": item["text"],
                "score": item["score"],
                "u_min": u_min,
                "u_max": u_max,
                "u_mid": (u_min + u_max) / 2.0,
                "v_min": v_min,
                "v_max": v_max,
                "v_mid": (v_min + v_max) / 2.0,
                "w": max(1.0, u_max - u_min),
                "h": max(1.0, v_max - v_min),
                "slope": residual_slope,
            }
        )

    return deskewed, {
        "angleDeg": round(math.degrees(theta), 2),
        "angleDispersionDeg": round(dispersion_deg, 2),
        "regionCount": len(deskewed),
    }


def _chain_rows(deskewed):
    """Stage A2: local-slope horizontal neighbor chaining resistant to skew and paper curl."""
    if not deskewed:
        return [], 20.0

    h_median = statistics.median(b["h"] for b in deskewed)
    boxes = sorted(deskewed, key=lambda b: (b["u_min"], b["v_mid"]))
    n = len(boxes)

    # Estimate local slope per box from nearby wide boxes within ±3.5 * h_median vertically.
    local_slopes = []
    for i, a in enumerate(boxes):
        nearby_s, nearby_w = [], []
        for b in boxes:
            if b["slope"] is not None and abs(b["v_mid"] - a["v_mid"]) <= 3.5 * h_median:
                nearby_s.append(b["slope"])
                nearby_w.append(b["w"])
        local_slopes.append(_weighted_median(nearby_s, nearby_w) if nearby_s else 0.0)

    # For each box, find best immediate right-hand neighbor on the same curled baseline.
    proposals = {}
    for i, a in enumerate(boxes):
        best_j = None
        best_cost = None
        slope_a = local_slopes[i]
        for j, b in enumerate(boxes):
            if i == j:
                continue
            if b["u_mid"] <= a["u_mid"]:
                continue
            h_gap = b["u_min"] - a["u_max"]
            if h_gap < -0.45 * min(a["w"], b["w"]):
                continue

            h_local = max(min(a["h"], b["h"]), 0.65 * h_median)
            # Direct normalized vertical overlap (vIoMin).
            v_overlap = max(0.0, min(a["v_max"], b["v_max"]) - max(a["v_min"], b["v_min"]))
            v_iomin = v_overlap / h_local

            # Slope-projected vertical center error across gap (handles curved baseline).
            du = b["u_mid"] - a["u_mid"]
            avg_slope = (slope_a + local_slopes[j]) / 2.0
            v_proj = a["v_mid"] + avg_slope * du
            v_err_proj = abs(b["v_mid"] - v_proj) / h_local
            v_err_flat = abs(b["v_mid"] - a["v_mid"]) / h_local
            v_err = min(v_err_proj, v_err_flat)

            # Allow same-row linking if strong vertical overlap OR small projected baseline error.
            if v_iomin < 0.35 and v_err > 0.48:
                continue
            if v_err > 0.62:
                continue

            # Prefer nearest-right non-skipping neighbor with minimal vertical error.
            cost = max(0.0, h_gap) + v_err * h_median * 2.5
            if best_cost is None or cost < best_cost:
                best_cost = cost
                best_j = j
                best_err = v_err
        if best_j is not None:
            proposals[i] = (best_j, best_err, best_cost)

    # Mutual-best conflict resolution: if multiple left boxes claim the same right box, keep closest.
    incoming = {}
    for i, (j, v_err, cost) in proposals.items():
        incoming.setdefault(j, []).append((i, v_err, cost))

    next_link = {}
    prev_link = {}
    for j, cands in incoming.items():
        cands.sort(key=lambda item: (item[1], item[2]))
        winner_i = cands[0][0]
        next_link[winner_i] = j
        prev_link[j] = winner_i

    # Extract chains starting from nodes without a predecessor.
    visited = set()
    chains = []
    for i in range(n):
        if i in prev_link or i in visited:
            continue
        chain = []
        cur = i
        while cur is not None and cur not in visited:
            visited.add(cur)
            chain.append(boxes[cur])
            cur = next_link.get(cur)
        chains.append(chain)

    # Any cycle remnants (defensive).
    for i in range(n):
        if i not in visited:
            chains.append([boxes[i]])

    logical_lines = []
    for chain in chains:
        chain.sort(key=lambda b: b["u_min"])
        parts = []
        frag_spans = []
        cursor = 0
        for frag in chain:
            if parts:
                parts.append(" ")
                cursor += 1
            start = cursor
            parts.append(frag["text"])
            cursor += len(frag["text"])
            frag_spans.append({**frag, "char_start": start, "char_end": cursor})
        full_text = "".join(parts)
        if _SEP_LINE_RE.fullmatch(full_text.strip()):
            continue
        logical_lines.append(
            {
                "text": full_text,
                "fragments": frag_spans,
                "region_ids": [f["region_id"] for f in frag_spans],
                "u_min": min(f["u_min"] for f in frag_spans),
                "u_max": max(f["u_max"] for f in frag_spans),
                "v_mid": statistics.median(f["v_mid"] for f in frag_spans),
                "h": statistics.median(f["h"] for f in frag_spans),
                "min_score": min(f["score"] for f in frag_spans),
                "mean_score": statistics.mean(f["score"] for f in frag_spans),
            }
        )

    logical_lines.sort(key=lambda ln: (ln["v_mid"], ln["u_min"]))
    for idx, ln in enumerate(logical_lines):
        ln["line_index"] = idx
        ln["line_id"] = f"L{idx + 1}"
    return logical_lines, h_median


def _span_geometry(line, start, end, u_left, u_span):
    """Map character span [start, end) back to its owning OCR fragment's normalized geometry & score."""
    matched = [f for f in line["fragments"] if f["char_end"] > start and f["char_start"] < end]
    if not matched:
        matched = line["fragments"]
    u_min = min(f["u_min"] for f in matched)
    u_max = max(f["u_max"] for f in matched)
    # Approximate intra-fragment horizontal position when left text & money share one OCR box.
    if len(matched) == 1 and len(matched[0]["text"]) > 0:
        f = matched[0]
        rel_s = max(0.0, (start - f["char_start"]) / len(f["text"]))
        rel_e = min(1.0, (end - f["char_start"]) / len(f["text"]))
        u_min = f["u_min"] + f["w"] * rel_s
        u_max = f["u_min"] + f["w"] * rel_e
    return {
        "u_min_norm": (u_min - u_left) / u_span,
        "u_max_norm": (u_max - u_left) / u_span,
        "score": min(f["score"] for f in matched),
        "region_ids": [f["region_id"] for f in matched],
    }


def _mask_non_monetary(text):
    """Replace non-monetary numeric traps with spaces (preserving character offsets)."""
    chars = list(text)
    vat_tags = []
    for m in _VAT_TAG_RE.finditer(text):
        vat_tags.append(m.group(0))
        for k in range(m.start(), m.end()):
            chars[k] = " "
    for pattern in (_CUIT_RE, _INVOICE_NO_RE, _DATE_RE, _TIME_RE, _LONG_CODE_RE, _PACK_MULTI_RE, _PACK_X_RE, _FLOUR_GRADE_RE):
        for m in pattern.finditer(text):
            for k in range(m.start(), m.end()):
                chars[k] = " "
    return "".join(chars), vat_tags


def _tokenize_and_infer_columns(logical_lines, scale=2):
    """Stage A3 + B1: infer right-aligned numeric columns and tokenize each logical line."""
    if not logical_lines:
        return [], {"rightAmountCol": 0.95, "unitPriceCol": None}

    us_left = sorted(ln["u_min"] for ln in logical_lines)
    us_right = sorted(ln["u_max"] for ln in logical_lines)
    u_left = us_left[max(0, int(len(us_left) * 0.05))]
    u_right = us_right[min(len(us_right) - 1, int(len(us_right) * 0.95))]
    u_span = max(1.0, u_right - u_left)

    # First pass: extract raw tokens & collect right-edge positions of monetary spans.
    right_edges = []
    secondary_edges = []
    tokenized = []

    for idx, ln in enumerate(logical_lines):
        raw_text = ln["text"]
        masked, vat_tags = _mask_non_monetary(raw_text)

        multipliers = []
        mult_spans = []
        for m in _MULTIPLIER_RE.finditer(masked):
            qty_c = _canonical_qty(m.group(1))
            unit_a = _parse_money_atomic(m.group(2), scale=scale)
            if qty_c is not None and unit_a is not None:
                geom = _span_geometry(ln, m.start(), m.end(), u_left, u_span)
                multipliers.append(
                    {
                        "qty_raw": m.group(1),
                        "qty_canonical": qty_c,
                        "unit_raw": m.group(2),
                        "unit_atomic": unit_a,
                        "start": m.start(),
                        "end": m.end(),
                        **geom,
                    }
                )
                mult_spans.append((m.start(), m.end()))

        # Mask pack-size units (e.g., "1.75 LTS", "0,500 ML") after multipliers, before money extraction.
        masked_for_money = list(masked)
        for m in _PACK_UNIT_RE.finditer(masked):
            if any(ms <= m.start() and m.end() <= me for ms, me in mult_spans):
                continue
            for k in range(m.start(), m.end()):
                masked_for_money[k] = " "
        masked_money_str = "".join(masked_for_money)

        moneys = []
        for m in _MONEY_RE.finditer(masked_money_str):
            # Skip unit prices already consumed inside a multiplier pair.
            if any(ms <= m.start() and m.end() <= me for ms, me in mult_spans):
                continue
            atomic = _parse_money_atomic(m.group(3), scale=scale)
            if atomic is None:
                continue
            negative = bool((m.group(1) == "-") or (m.group(2) == "-") or (m.group(4) and "-" in m.group(4)))
            tok_start = m.start() + (len(m.group(0)) - len(m.group(0).lstrip()))
            tok_end = m.end() - (len(m.group(0)) - len(m.group(0).rstrip()))
            geom = _span_geometry(ln, tok_start, tok_end, u_left, u_span)
            moneys.append(
                {
                    "raw": m.group(3),
                    "atomic": atomic,
                    "negative": negative,
                    "start": tok_start,
                    "end": tok_end,
                    **geom,
                }
            )

        if moneys:
            right_edges.append(moneys[-1]["u_max_norm"])
            if len(moneys) >= 2:
                secondary_edges.append(moneys[-2]["u_max_norm"])

        tokenized.append(
            {
                **ln,
                "u_min_norm": (ln["u_min"] - u_left) / u_span,
                "u_max_norm": (ln["u_max"] - u_left) / u_span,
                "v_rel": idx / max(1, len(logical_lines) - 1),
                "masked": masked,
                "vat_tags": vat_tags,
                "multipliers": multipliers,
                "moneys": moneys,
            }
        )

    # 1D peak clustering on rightmost money edges (radius 0.06).
    def cluster_peak(edges, min_val=0.72):
        filtered = [e for e in edges if e >= min_val]
        if not filtered:
            return None
        best_center, best_count = None, -1
        for e in filtered:
            members = [x for x in filtered if abs(x - e) <= 0.06]
            if len(members) > best_count:
                best_count = len(members)
                best_center = statistics.median(members)
        return round(best_center, 3)

    right_col = cluster_peak(right_edges, min_val=0.72) or 0.95
    unit_col = cluster_peak(
        [e for e in secondary_edges if e <= right_col - 0.12],
        min_val=0.45,
    )
    col_info = {"rightAmountCol": right_col, "unitPriceCol": unit_col}

    # Second pass: enrich each line with column alignment, tabular detection, and lexical signals.
    for ln in tokenized:
        raw_text = ln["text"]
        moneys = ln["moneys"]
        multipliers = ln["multipliers"]

        right_money = None
        if moneys:
            last_m = moneys[-1]
            tail_after_m = _TRAILING_CURR_RE.sub("", raw_text[last_m["end"] :])
            trailing_alpha = bool(re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", tail_after_m))
            prefix_has_alpha = bool(re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", raw_text[: last_m["start"]]))
            if last_m["u_max_norm"] >= right_col - 0.16:
                right_money = last_m
            elif len(moneys) == 1 and not trailing_alpha and (
                (not multipliers and last_m["u_max_norm"] >= 0.45)
                or (multipliers and prefix_has_alpha and last_m["start"] > multipliers[0]["end"])
                or (not multipliers and bool(_TOTAL_RE.search(raw_text) or _SUBTOTAL_RE.search(raw_text)))
            ):
                right_money = last_m

        # Check ambiguous integer-only money in the right column (OCR dropped decimal separator).
        ambiguous_money = False
        if not moneys and ln["fragments"]:
            last_frag = ln["fragments"][-1]
            last_u_max = (last_frag["u_max"] - u_left) / u_span
            if (
                last_u_max >= right_col - 0.10
                and _AMBIGUOUS_INT_RE.fullmatch(last_frag["text"])
                and not _HEADER_KW_RE.search(raw_text)
                and not _FOOTER_RE.search(raw_text)
                and not _DATE_RE.search(raw_text)
                and not _TIME_RE.search(raw_text)
                and not _AMBIGUOUS_HDR_ID_RE.search(raw_text)
            ):
                ambiguous_money = True

        # Extract candidate description text by removing consumed multiplier & money spans.
        cut_end = len(raw_text)
        if right_money is not None:
            cut_end = min(cut_end, right_money["start"])
        if len(moneys) >= 2 and moneys[-2]["u_max_norm"] >= 0.45:
            cut_end = min(cut_end, moneys[-2]["start"])

        prefix = raw_text[:cut_end]
        # Strip inline multiplier if present at start/end of prefix.
        inline_mult = multipliers[0] if multipliers else None
        if inline_mult is not None and inline_mult["end"] <= cut_end + 1:
            desc_raw = (raw_text[: inline_mult["start"]] + " " + raw_text[inline_mult["end"] : cut_end]).strip()
        else:
            desc_raw = prefix.strip()

        # Tabular 4/5-column check: leading quantity + text (+ optional VAT rate col) + unit price + line amount.
        tabular = None
        if len(moneys) >= 2 and not multipliers and right_money is not None:
            m_lead = _LEAD_QTY_RE.match(raw_text[: moneys[-2]["start"]])
            if m_lead:
                qty_c = _canonical_qty(m_lead.group(1))
                desc_stop = moneys[-2]["start"]
                if (
                    len(moneys) >= 3
                    and moneys[-3]["start"] > m_lead.end()
                    and moneys[-3]["atomic"] in {0, 1050, 2100, 2700}
                ):
                    desc_stop = moneys[-3]["start"]
                desc_mid = raw_text[m_lead.end() : desc_stop].strip()
                if qty_c is not None and re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", desc_mid):
                    tabular = {
                        "qty_canonical": qty_c,
                        "qty_raw": m_lead.group(1),
                        "desc_raw": desc_mid,
                        "unit_money": moneys[-2],
                        "line_money": right_money,
                    }
                    desc_raw = desc_mid

        desc_clean = _TRAILING_VAT_RE.sub("", desc_raw).strip(" -*•")
        has_alpha = bool(re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", desc_clean))
        pure_mult_line = bool(inline_mult is not None and not has_alpha)
        left_unit_echo = bool(
            len(moneys) == 1
            and right_money is None
            and not has_alpha
            and not multipliers
            and not moneys[0]["negative"]
            and moneys[0]["u_max_norm"] <= right_col - 0.30
        )

        # Lexical flags (mutually aware).
        is_payment_only = bool(_PAYMENT_ONLY_RE.search(raw_text))
        is_col_header = bool(len(_COL_HEADER_WORDS_RE.findall(raw_text)) >= 2 and not moneys and not multipliers)
        is_tax_info = bool(_TAX_INFO_RE.search(raw_text))
        is_subtotal = bool(_SUBTOTAL_RE.search(raw_text))
        is_disc_included = bool(_DISC_INCLUDED_RE.search(raw_text))
        is_disc_info = bool(_DISC_INFO_RE.search(raw_text))
        is_disc_summary_label = bool(_DISC_SUMMARY_LABEL_RE.search(raw_text))
        is_disc_kw = bool(_DISC_KW_RE.search(raw_text)) and not is_tax_info
        is_total = bool(_TOTAL_RE.search(raw_text)) and not _TOTAL_EXCL_RE.search(raw_text) and not is_tax_info
        # A negative right-aligned amount is a discount/promo deduction, never a payment tender.
        is_tender = (
            bool(_TENDER_RE.search(raw_text))
            and not is_total
            and not is_subtotal
            and not (right_money is not None and right_money["negative"])
        )
        is_footer = bool(_FOOTER_RE.search(raw_text))
        is_header_kw = (
            (
                bool(_HEADER_KW_RE.search(raw_text))
                or (bool(_DATE_RE.search(raw_text)) and bool(_TIME_RE.search(raw_text)) and ln["v_rel"] < 0.55)
            )
            and not is_total
            and not is_tax_info
        )
        is_numeric_plu = bool(
            not has_alpha
            and not moneys
            and not multipliers
            and not is_total
            and not is_subtotal
            and not is_tender
            and not is_tax_info
            and not is_footer
            and re.fullmatch(r"\s*\d{3,14}\s*", raw_text)
        )

        ln.update(
            {
                "right_money": right_money,
                "ambiguous_money": ambiguous_money,
                "inline_mult": inline_mult,
                "tabular": tabular,
                "desc_raw": desc_raw,
                "desc_clean": desc_clean,
                "has_alpha": has_alpha,
                "pure_mult_line": pure_mult_line,
                "left_unit_echo": left_unit_echo,
                "is_payment_only": is_payment_only,
                "is_col_header": is_col_header,
                "is_header_kw": is_header_kw,
                "is_tax_info": is_tax_info,
                "is_subtotal": is_subtotal,
                "is_total": is_total,
                "is_tender": is_tender,
                "is_disc_included": is_disc_included,
                "is_disc_info": is_disc_info,
                "is_disc_summary_label": is_disc_summary_label,
                "is_disc_kw": is_disc_kw,
                "is_footer": is_footer,
                "is_numeric_plu": is_numeric_plu,
            }
        )

    return tokenized, col_info


def _emission_scores(ln, total_lines):
    """Score each of the 15 states for one tokenized logical line (Tier 0 calibrated weights)."""
    scores = {state: _NEG_INF for state in STATES}
    rm = ln["right_money"]
    has_rm = rm is not None
    has_neg_rm = bool(has_rm and rm["negative"])
    has_mult = ln["inline_mult"] is not None
    has_tab = ln["tabular"] is not None
    has_alpha = ln["has_alpha"]
    pure_mult = ln["pure_mult_line"]
    v_rel = ln["v_rel"]

    # Special unambiguous structural keywords dominate cleanly.
    if ln["is_col_header"]:
        scores["COL_HEADER"] = 14.0
        scores["HEADER"] = 2.0
        return scores

    if ln["is_tax_info"]:
        scores["TAX_INFO"] = 15.0
        scores["POST_TAX_INFO"] = 15.0
        scores["FOOTER"] = 4.0
        if not has_rm and v_rel < 0.45:
            scores["HEADER"] = 5.0
        return scores

    if ln["is_total"]:
        scores["TOTAL"] = 16.0 if has_rm else 8.0
        if has_rm and not ln["is_subtotal"]:
            # Low fallback allows post-tender VAT table summary rows (e.g., "TOTAL: 3,45 0,34")
            # while staying >10 pts below TOTAL->TOTAL so conflicting grand totals still trigger ambiguous_total.
            scores["FOOTER"] = 0.5
            if len(ln["moneys"]) >= 2:
                scores["POST_TAX_INFO"] = 4.0
            return scores

    if ln["is_subtotal"]:
        scores["SUBTOTAL"] = 15.0 if has_rm else 10.0
        return scores

    if ln["is_disc_info"]:
        scores["INFO_DISC"] = 15.0 if has_rm else 10.0
        scores["POST_INFO_DISC"] = 15.0 if has_rm else 10.0
        scores["FOOTER"] = 4.0
        return scores

    if ln["is_tender"]:
        scores["TENDER"] = 15.0 if has_rm else 9.0
        scores["FOOTER"] = 4.0
        if not has_rm:
            if v_rel < 0.65:
                scores["HEADER"] = 4.5
            if has_alpha:
                scores["ITEM_DESC_LEAD"] = 3.0
                scores["BODY_NOISE"] = 1.5
        return scores

    if ln["is_footer"]:
        scores["FOOTER"] = 14.0
        if v_rel <= 0.35 and not has_rm:
            scores["HEADER"] = 6.0
        return scores

    # Header scoring (top zone, no right-aligned money or explicit header keywords).
    if ln["is_header_kw"] and not has_rm and not has_mult:
        scores["HEADER"] = 14.0
        scores["FOOTER"] = 1.5
        scores["BODY_NOISE"] = 1.0
    elif not has_rm and not has_mult and not ln["is_disc_kw"] and v_rel <= 0.35:
        # Top non-monetary line could be header or start of wrapped/2-line item description.
        scores["HEADER"] = 6.5 if ln["line_index"] <= 4 else 2.0
    elif not has_rm and not has_mult and not ln["is_disc_kw"]:
        scores["HEADER"] = -2.0

    # Any line without right-aligned money can legally act as FOOTER (post-TOTAL text) or BODY_NOISE.
    if not has_rm and not has_mult:
        scores["FOOTER"] = max(scores["FOOTER"], 3.0 if v_rel >= 0.70 else 1.5)
        if not ln["moneys"]:
            scores["BODY_NOISE"] = max(scores["BODY_NOISE"], 1.5)
        elif ln["left_unit_echo"]:
            scores["BODY_NOISE"] = max(scores["BODY_NOISE"], 5.0)
    elif has_mult and not has_rm and not pure_mult:
        # Non-pure multiplier lines without right money (e.g., post-total installment info).
        scores["FOOTER"] = max(scores["FOOTER"], 1.5)
        if v_rel <= 0.35:
            scores["HEADER"] = max(scores["HEADER"], 1.0)

    # Discount lines (item-scoped vs receipt-scoped).
    if ln["is_disc_kw"] or ln["is_disc_included"] or has_neg_rm:
        if has_rm:
            scores["ITEM_DISC"] = 12.5 if (ln["is_disc_included"] or has_neg_rm or ln["is_disc_kw"]) else 6.0
            scores["RECEIPT_DISC"] = 12.0 if (not ln["is_disc_included"]) else 4.0
            if ln["is_disc_kw"] and not has_neg_rm and not ln["is_disc_included"]:
                # Unsigned ambiguous discount stays tagged as discount (not item) so Stage C marks unknown!
                scores["ITEM_DISC"] = 12.5
                scores["RECEIPT_DISC"] = 11.5
            if v_rel >= 0.55:
                # Post-TOTAL itemized offer breakdown / summary lines stay reachable in FOOTER.
                scores["FOOTER"] = max(scores["FOOTER"], 0.5)
        else:
            scores["FOOTER"] = max(scores["FOOTER"], 2.0)
            scores["HEADER"] = max(scores["HEADER"], 1.0)
            if has_alpha:
                # Unpriced product lines containing promo words (e.g., "PACK AHORRO") stay valid descriptions.
                scores["ITEM_DESC_LEAD"] = max(scores["ITEM_DESC_LEAD"], 6.5)
                scores["ITEM_DESC_CONT"] = max(scores["ITEM_DESC_CONT"], 6.0)

    # Pure multiplier lines: either leading (2 x 1.500,00) or trailing with right amount (2 x 1.500,00   3.000,00).
    if pure_mult:
        if has_rm:
            scores["ITEM_DETAIL_TRAIL"] = 15.0
        else:
            scores["ITEM_QTY_LEAD"] = 15.0
        return scores

    # Tabular 4/5-column item row.
    if has_tab and not ln["is_disc_kw"] and not has_neg_rm:
        scores["ITEM_FULL"] = 15.0
        return scores

    # Ordinary 1-line item (description + right-aligned positive/zero money).
    if has_rm and not has_neg_rm and has_alpha and not ln["is_disc_kw"]:
        scores["ITEM_FULL"] = 12.5 + (2.0 if has_mult else 0.0)
        # Could also be final wrapped line carrying the amount after ITEM_DESC_LEAD.
        scores["ITEM_DESC_CONT"] = 12.0 if not has_mult else 6.0
        if v_rel >= 0.55:
            # Post-total unlabeled monetary line (e.g., tender without known keyword) stays reachable in FOOTER.
            scores["FOOTER"] = max(scores["FOOTER"], 0.5)
    elif has_rm and not has_neg_rm and not has_alpha and not has_mult:
        # Standalone right-aligned amount line (e.g., barcode + amount following description).
        scores["ITEM_DETAIL_TRAIL"] = 10.0
        if v_rel >= 0.55:
            scores["FOOTER"] = max(scores["FOOTER"], 0.5)
            if "%" in ln["text"] and len(ln["moneys"]) >= 2:
                scores["POST_TAX_INFO"] = max(scores["POST_TAX_INFO"], 6.0)

    # Description-only line (no money, no multiplier, has letters):
    # candidate for ITEM_DESC_LEAD (desc-first or wrapped) or ITEM_DESC_CONT (second line of wrap).
    if not has_rm and not has_mult and has_alpha and not ln["is_header_kw"]:
        # Prefer item description once past initial header lines or if followed by detail/amount.
        scores["ITEM_DESC_LEAD"] = max(scores["ITEM_DESC_LEAD"], 7.5 if ln["line_index"] >= 2 else 3.5)
        scores["ITEM_DESC_CONT"] = max(scores["ITEM_DESC_CONT"], 7.2 if ln["line_index"] >= 3 else 2.0)
        if ln["vat_tags"]:
            # Inline VAT tag like (21,00) strongly signals a product description line.
            scores["ITEM_DESC_LEAD"] = max(scores["ITEM_DESC_LEAD"], 11.0)

    # Ambiguous money line inside body: treat as ITEM_FULL / ITEM_DETAIL_TRAIL candidate so Stage C flags it.
    if ln["ambiguous_money"]:
        if has_alpha:
            scores["ITEM_FULL"] = max(scores["ITEM_FULL"], 10.0)
        else:
            scores["ITEM_DETAIL_TRAIL"] = max(scores["ITEM_DETAIL_TRAIL"], 10.0)

    return scores


def _transition_score(prev_state, next_state, prev_ln, next_ln):
    """Hard monotonic zone transition lattice + Argentine POS multi-line bonuses."""
    # Start-of-receipt allowed states.
    if prev_state is None:
        if next_state in ("HEADER", "COL_HEADER", "ITEM_FULL", "ITEM_QTY_LEAD", "ITEM_DESC_LEAD"):
            return 2.0 if next_state == "HEADER" else 0.0
        return _NEG_INF

    zone1 = {"HEADER", "COL_HEADER"}
    zone2 = {"ITEM_FULL", "ITEM_QTY_LEAD", "ITEM_DESC_LEAD", "ITEM_DESC_CONT", "ITEM_DETAIL_TRAIL", "ITEM_DISC", "BODY_NOISE"}
    zone3_pre_total = {"SUBTOTAL", "RECEIPT_DISC", "TAX_INFO", "INFO_DISC"}
    zone_post = {"TOTAL", "TENDER", "POST_TAX_INFO", "POST_INFO_DISC", "FOOTER"}

    # Hard zone monotonicity: once summary/total/tender/footer starts, NEVER return to items or header.
    if prev_state in (zone3_pre_total | zone_post) and next_state in (zone1 | zone2):
        return _NEG_INF
    if prev_state in zone_post and next_state in zone3_pre_total:
        return _NEG_INF
    if prev_state == "TOTAL" and next_state == "TOTAL":
        return -4.0  # Duplicate TOTAL allowed only with penalty so Stage C catches ambiguous_total.
    if prev_state in ("TENDER", "POST_TAX_INFO", "POST_INFO_DISC", "FOOTER") and next_state == "TOTAL":
        return _NEG_INF

    # Zone 1 transitions.
    if prev_state == "HEADER":
        if next_state == "HEADER":
            return 1.5
        if next_state == "COL_HEADER":
            return 3.0
        if next_state in ("ITEM_FULL", "ITEM_QTY_LEAD", "ITEM_DESC_LEAD"):
            return 1.0
        if next_state in ("TENDER", "FOOTER", "TOTAL", "SUBTOTAL"):
            return 0.0
        return _NEG_INF

    if prev_state == "COL_HEADER":
        if next_state in ("ITEM_FULL", "ITEM_QTY_LEAD", "ITEM_DESC_LEAD", "BODY_NOISE"):
            return 3.0 if next_state != "BODY_NOISE" else 0.5
        return _NEG_INF

    # Zone 2 multi-line attachment rules.
    if prev_state == "ITEM_QTY_LEAD":
        # Leading qty x unit MUST be followed by its description/item line (optionally across a numeric PLU).
        if next_state in ("ITEM_FULL", "ITEM_DESC_LEAD"):
            return 5.0
        if next_state == "BODY_NOISE" and next_ln["is_numeric_plu"]:
            return 2.5
        return _NEG_INF

    if prev_state == "ITEM_DESC_LEAD":
        # Description lead expects either wrapped continuation or trailing detail/price line.
        if next_state == "ITEM_DETAIL_TRAIL":
            return 5.5
        if next_state == "ITEM_DESC_CONT":
            return 4.5
        return _NEG_INF

    if prev_state == "ITEM_DESC_CONT":
        prev_closed = prev_ln["right_money"] is not None
        if not prev_closed:
            # Wrapped description still awaits its trailing price/detail line.
            if next_state == "ITEM_DETAIL_TRAIL":
                return 5.5
            if next_state == "ITEM_DESC_CONT":
                return 1.5
            return _NEG_INF
        # Wrapped description closed with right-aligned amount: next item, discount, note, or summary!
        if next_state in ("ITEM_FULL", "ITEM_QTY_LEAD", "ITEM_DESC_LEAD", "ITEM_DISC"):
            return 2.0
        if next_state == "BODY_NOISE":
            return 0.5
        if next_state in ("SUBTOTAL", "RECEIPT_DISC", "INFO_DISC", "TOTAL", "TAX_INFO", "FOOTER"):
            return 1.5
        return _NEG_INF

    if prev_state in ("ITEM_FULL", "ITEM_DETAIL_TRAIL", "ITEM_DISC", "BODY_NOISE"):
        if next_state in ("ITEM_FULL", "ITEM_QTY_LEAD", "ITEM_DESC_LEAD"):
            return 2.0
        if next_state == "ITEM_DISC":
            return 2.5 if prev_state != "BODY_NOISE" else 1.5
        if next_state == "BODY_NOISE":
            return 0.5
        if next_state in ("SUBTOTAL", "RECEIPT_DISC", "INFO_DISC", "TOTAL", "TAX_INFO", "FOOTER"):
            return 1.5
        return _NEG_INF

    # Zone 3 pre-total transitions.
    if prev_state in zone3_pre_total:
        if next_state in ("RECEIPT_DISC", "TAX_INFO", "TOTAL", "SUBTOTAL", "INFO_DISC", "FOOTER"):
            return 1.5
        if next_state == "TENDER":
            return 0.5
        return _NEG_INF

    # Zone 4 & 5 post-total transitions (strictly acyclic — never re-enter Zone 3 or TOTAL).
    if prev_state in zone_post:
        if next_state in ("TENDER", "POST_INFO_DISC", "POST_TAX_INFO", "FOOTER"):
            return 1.5
        return _NEG_INF

    return _NEG_INF


def _viterbi_beam(tokenized, beam_width=5):
    """Top-K Viterbi beam search over the 15-state monotonic transition lattice."""
    if not tokenized:
        return []
    n = len(tokenized)
    emits = [_emission_scores(ln, n) for ln in tokenized]

    # beam[state] = list of (score, path_tuple) sorted descending, max length beam_width.
    beam = {}
    for st in STATES:
        e = emits[0][st]
        t = _transition_score(None, st, None, tokenized[0])
        if e > _NEG_INF / 2 and t > _NEG_INF / 2:
            beam[st] = [(e + t, (st,))]

    for i in range(1, n):
        next_beam = {}
        for st in STATES:
            e = emits[i][st]
            if e <= _NEG_INF / 2:
                continue
            cands = []
            for prev_st, paths in beam.items():
                t = _transition_score(prev_st, st, tokenized[i - 1], tokenized[i])
                if t <= _NEG_INF / 2:
                    continue
                for prev_score, prev_path in paths:
                    cands.append((prev_score + t + e, prev_path + (st,)))
            if cands:
                cands.sort(key=lambda item: item[0], reverse=True)
                next_beam[st] = cands[:beam_width]
        beam = next_beam
        if not beam:
            return []

    all_final = []
    for paths in beam.values():
        all_final.extend(paths)
    all_final.sort(key=lambda item: item[0], reverse=True)
    return all_final[:beam_width]


def _classify_discount_accounting(ln):
    """Evidence-backed discount accounting per EXTRACTOR-CONTRACT.md (never guessed to balance)."""
    if ln["is_disc_included"]:
        return "already_in_items"
    if ln["is_disc_info"]:
        return "informational"
    rm = ln["right_money"]
    if rm is not None and rm["negative"]:
        return "deduct_from_items"
    # Unsigned ambiguous discount line without clear textual evidence MUST be unknown.
    return "unknown"


def _is_zero_promo_label(desc_text: str, amount_atomic: int) -> bool:
    """Zero-value promotional labels are not merchandise per EXTRACTOR-CONTRACT.md."""
    return amount_atomic == 0 and bool(_DISC_KW_RE.search(desc_text))


def _matches_preceding_item_echo(echo_atomic: int, prev_item: dict) -> bool:
    """True only when a left-aligned unit-price echo matches the immediately preceding item."""
    prev_tot = int(prev_item["lineTotalAtomic"])
    if echo_atomic == prev_tot:
        return True
    if prev_item.get("quantity") is not None:
        q = Decimal(prev_item["quantity"])
        expected = int((q * Decimal(echo_atomic)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if expected == prev_tot:
            return True
    return echo_atomic > 0 and prev_tot % echo_atomic == 0 and 1 <= (prev_tot // echo_atomic) <= 20


def _assemble_hypothesis(tokenized, path, scale=2):
    """Assemble structured items, discounts, totals, and diagnostics from one Viterbi state path."""
    items = []
    discounts = []
    totals = []
    subtotals = []
    tax_entries = []
    tender_entries = []
    orphan_money_lines = []
    incomplete_items = []
    ambiguous_money_lines = []
    numeric_scores = []

    pending_qty = None
    pending_desc = None
    seen_item_zone = False
    in_post_item_zone = False
    seen_subtotal = False

    for ln, state in zip(tokenized, path):
        if state == "SUBTOTAL":
            seen_subtotal = True
            if ln["right_money"] is not None:
                subtotals.append({"raw": ln["right_money"]["raw"], "amountAtomic": str(ln["right_money"]["atomic"]), "line_id": ln["line_id"]})
        elif state in ("TAX_INFO", "POST_TAX_INFO") and ln["right_money"] is not None:
            tax_entries.append({
                "label": ln["desc_clean"] or ln["text"],
                "raw": ln["right_money"]["raw"],
                "amountAtomic": str(ln["right_money"]["atomic"]),
                "line_id": ln["line_id"],
            })
        elif state == "TENDER":
            tender_entries.append({
                "label": ln["desc_clean"] or ln["text"],
                "rawText": ln["text"],
                "amountRaw": ln["right_money"]["raw"] if ln["right_money"] else "",
                "line_id": ln["line_id"],
            })
        if state in ("ITEM_FULL", "ITEM_QTY_LEAD", "ITEM_DESC_LEAD", "ITEM_DESC_CONT", "ITEM_DETAIL_TRAIL", "ITEM_DISC", "BODY_NOISE"):
            seen_item_zone = True
        elif seen_item_zone and state in ("SUBTOTAL", "RECEIPT_DISC", "TOTAL", "TENDER", "POST_TAX_INFO", "POST_INFO_DISC", "FOOTER"):
            in_post_item_zone = True
            if pending_qty is not None or pending_desc is not None:
                incomplete_items.append(ln["line_id"])
                pending_qty = None
                pending_desc = None

        if ln["ambiguous_money"] and seen_item_zone and not in_post_item_zone:
            ambiguous_money_lines.append(ln["line_id"])

        if state == "ITEM_QTY_LEAD":
            if pending_qty is not None:
                incomplete_items.append(ln["line_id"])
            mult = ln["inline_mult"]
            pending_qty = {
                "quantity": mult["qty_canonical"] if mult else None,
                "quantityRaw": mult["qty_raw"] if mult else None,
                "unitPriceAtomic": str(mult["unit_atomic"]) if mult else None,
                "unitPriceRaw": mult["unit_raw"] if mult else None,
                "region_ids": list(ln["region_ids"]),
                "line_ids": [ln["line_id"]],
                "score": mult["score"] if mult else ln["min_score"],
            }
            if mult:
                numeric_scores.append(mult["score"])

        elif state == "ITEM_DESC_LEAD":
            if pending_desc is not None:
                incomplete_items.append(ln["line_id"])
            pending_desc = {
                "parts": [ln["desc_clean"]],
                "raw_parts": [ln["desc_raw"]],
                "region_ids": list(ln["region_ids"]),
                "line_ids": [ln["line_id"]],
            }

        elif state == "ITEM_DESC_CONT":
            if pending_desc is None:
                incomplete_items.append(ln["line_id"])
                continue
            if ln["desc_clean"]:
                pending_desc["parts"].append(ln["desc_clean"])
                pending_desc["raw_parts"].append(ln["desc_raw"])
            pending_desc["region_ids"].extend(ln["region_ids"])
            pending_desc["line_ids"].append(ln["line_id"])
            rm = ln["right_money"]
            if rm is not None:
                qty_val = pending_qty["quantity"] if pending_qty else None
                qty_raw = pending_qty["quantityRaw"] if pending_qty else None
                unit_val = pending_qty["unitPriceAtomic"] if pending_qty else None
                unit_raw = pending_qty["unitPriceRaw"] if pending_qty else None
                src_regions = (pending_qty["region_ids"] if pending_qty else []) + pending_desc["region_ids"]
                src_lines = (pending_qty["line_ids"] if pending_qty else []) + pending_desc["line_ids"]
                if ln["inline_mult"] and qty_val is None:
                    qty_val = ln["inline_mult"]["qty_canonical"]
                    qty_raw = ln["inline_mult"]["qty_raw"]
                    unit_val = str(ln["inline_mult"]["unit_atomic"])
                    unit_raw = ln["inline_mult"]["unit_raw"]
                    numeric_scores.append(ln["inline_mult"]["score"])
                desc_joined = " ".join(p for p in pending_desc["parts"] if p).strip()
                raw_joined = " ".join(p for p in pending_desc["raw_parts"] if p).strip()
                if not _is_zero_promo_label(desc_joined, rm["atomic"]):
                    numeric_scores.append(rm["score"])
                    items.append(
                        {
                            "description": desc_joined,
                            "rawDescription": raw_joined,
                            "quantity": qty_val,
                            "quantityRaw": qty_raw,
                            "unitPriceAtomic": unit_val,
                            "unitPriceRaw": unit_raw,
                            "lineTotalAtomic": str(rm["atomic"]),
                            "lineTotalRaw": rm["raw"],
                            "sourceLineIds": src_lines,
                            "sourceRegionIds": src_regions,
                        }
                    )
                pending_desc = None
                pending_qty = None

        elif state == "ITEM_DETAIL_TRAIL":
            rm = ln["right_money"]
            if pending_desc is None or rm is None:
                incomplete_items.append(ln["line_id"])
                pending_desc = None
                pending_qty = None
                continue
            mult = ln["inline_mult"]
            qty_val = mult["qty_canonical"] if mult else (pending_qty["quantity"] if pending_qty else None)
            qty_raw = mult["qty_raw"] if mult else (pending_qty["quantityRaw"] if pending_qty else None)
            unit_val = str(mult["unit_atomic"]) if mult else (pending_qty["unitPriceAtomic"] if pending_qty else None)
            unit_raw = mult["unit_raw"] if mult else (pending_qty["unitPriceRaw"] if pending_qty else None)
            src_regions = (pending_qty["region_ids"] if pending_qty else []) + pending_desc["region_ids"] + list(ln["region_ids"])
            src_lines = (pending_qty["line_ids"] if pending_qty else []) + pending_desc["line_ids"] + [ln["line_id"]]
            desc_joined = " ".join(p for p in pending_desc["parts"] if p).strip()
            raw_joined = " ".join(p for p in pending_desc["raw_parts"] if p).strip()
            if not _is_zero_promo_label(desc_joined, rm["atomic"]):
                if mult:
                    numeric_scores.append(mult["score"])
                numeric_scores.append(rm["score"])
                items.append(
                    {
                        "description": desc_joined,
                        "rawDescription": raw_joined,
                        "quantity": qty_val,
                        "quantityRaw": qty_raw,
                        "unitPriceAtomic": unit_val,
                        "unitPriceRaw": unit_raw,
                        "lineTotalAtomic": str(rm["atomic"]),
                        "lineTotalRaw": rm["raw"],
                        "sourceLineIds": src_lines,
                        "sourceRegionIds": src_regions,
                    }
                )
            pending_desc = None
            pending_qty = None

        elif state == "ITEM_FULL":
            rm = ln["right_money"]
            if rm is None:
                incomplete_items.append(ln["line_id"])
                pending_qty = None
                continue
            tab = ln["tabular"]
            mult = ln["inline_mult"]
            if tab is not None:
                qty_val = tab["qty_canonical"]
                qty_raw = tab["qty_raw"]
                unit_val = str(tab["unit_money"]["atomic"])
                unit_raw = tab["unit_money"]["raw"]
                numeric_scores.append(tab["unit_money"]["score"])
                desc_clean = _TRAILING_VAT_RE.sub("", tab["desc_raw"]).strip(" -*•")
                desc_raw = tab["desc_raw"]
            elif pending_qty is not None:
                qty_val = pending_qty["quantity"]
                qty_raw = pending_qty["quantityRaw"]
                unit_val = pending_qty["unitPriceAtomic"]
                unit_raw = pending_qty["unitPriceRaw"]
                desc_clean = ln["desc_clean"]
                desc_raw = ln["desc_raw"]
            elif mult is not None:
                qty_val = mult["qty_canonical"]
                qty_raw = mult["qty_raw"]
                unit_val = str(mult["unit_atomic"])
                unit_raw = mult["unit_raw"]
                numeric_scores.append(mult["score"])
                desc_clean = ln["desc_clean"]
                desc_raw = ln["desc_raw"]
            else:
                qty_val = None
                qty_raw = None
                unit_val = None
                unit_raw = None
                desc_clean = ln["desc_clean"]
                desc_raw = ln["desc_raw"]

            src_regions = (pending_qty["region_ids"] if pending_qty else []) + list(ln["region_ids"])
            src_lines = (pending_qty["line_ids"] if pending_qty else []) + [ln["line_id"]]
            if not _is_zero_promo_label(desc_clean, rm["atomic"]):
                numeric_scores.append(rm["score"])
                items.append(
                    {
                        "description": desc_clean,
                        "rawDescription": desc_raw,
                        "quantity": qty_val,
                        "quantityRaw": qty_raw,
                        "unitPriceAtomic": unit_val,
                        "unitPriceRaw": unit_raw,
                        "lineTotalAtomic": str(rm["atomic"]),
                        "lineTotalRaw": rm["raw"],
                        "sourceLineIds": src_lines,
                        "sourceRegionIds": src_regions,
                    }
                )
            pending_qty = None

        elif state in ("ITEM_DISC", "RECEIPT_DISC", "INFO_DISC", "POST_INFO_DISC"):
            rm = ln["right_money"]
            if rm is None:
                continue
            numeric_scores.append(rm["score"])
            has_item_deducts = any(
                d["scope"] == "item" and d["accounting"] == "deduct_from_items" for d in discounts
            )
            if state in ("INFO_DISC", "POST_INFO_DISC"):
                accounting = "informational"
            elif state == "RECEIPT_DISC" and seen_subtotal and has_item_deducts and ln["is_disc_summary_label"]:
                # Explicit plural promo summary after gross SUBTOTAL repeating inline item discounts.
                accounting = "informational"
            else:
                accounting = _classify_discount_accounting(ln)
            if state == "ITEM_DISC" and items:
                discounts.append(
                    {
                        "scope": "item",
                        "itemIndex": len(items) - 1,
                        "label": ln["desc_clean"] or ln["text"],
                        "amountAtomic": str(rm["atomic"]),
                        "amountRaw": rm["raw"],
                        "accounting": accounting,
                        "sourceLineIds": [ln["line_id"]],
                        "sourceRegionIds": list(ln["region_ids"]),
                    }
                )
            else:
                discounts.append(
                    {
                        "scope": "receipt",
                        "label": ln["desc_clean"] or ln["text"],
                        "amountAtomic": str(rm["atomic"]),
                        "amountRaw": rm["raw"],
                        "accounting": accounting,
                        "sourceLineIds": [ln["line_id"]],
                        "sourceRegionIds": list(ln["region_ids"]),
                    }
                )

        elif state == "TOTAL":
            rm = ln["right_money"]
            if rm is not None and not rm["negative"]:
                numeric_scores.append(rm["score"])
                totals.append(
                    {
                        "amountAtomic": str(rm["atomic"]),
                        "raw": rm["raw"],
                        "line_id": ln["line_id"],
                        "region_ids": list(ln["region_ids"]),
                        "score": rm["score"],
                    }
                )

        else:
            # Check for unexplained monetary lines trapped inside the item block.
            if seen_item_zone and not in_post_item_zone and ln["moneys"] and state not in ("SUBTOTAL", "TAX_INFO"):
                if state == "BODY_NOISE" and ln["left_unit_echo"] and items and _matches_preceding_item_echo(ln["moneys"][0]["atomic"], items[-1]):
                    continue
                orphan_money_lines.append(ln["line_id"])

    if pending_qty is not None or pending_desc is not None:
        incomplete_items.append("EOF")

    return {
        "items": items,
        "discounts": discounts,
        "totals": totals,
        "subtotals": subtotals,
        "tax_entries": tax_entries,
        "tender_entries": tender_entries,
        "orphan_money_lines": orphan_money_lines,
        "incomplete_items": incomplete_items,
        "ambiguous_money_lines": ambiguous_money_lines,
        "numeric_scores": numeric_scores,
        "path": list(path),
    }


def _evaluate_accounting(assembled, scale=2):
    """Stage C exact-decimal integer accounting verification + read-only qty*unit diagnostic."""
    items = assembled["items"]
    discounts = assembled["discounts"]
    totals = assembled["totals"]

    item_sum = sum(int(i["lineTotalAtomic"]) for i in items)
    item_deducts = {}
    receipt_deduct = 0
    unknown_discounts = 0
    negative_invariant_fail = False

    for d in discounts:
        amt = int(d["amountAtomic"])
        if d["accounting"] == "unknown":
            unknown_discounts += 1
        elif d["accounting"] == "deduct_from_items":
            if d["scope"] == "item":
                idx = d["itemIndex"]
                item_deducts[idx] = item_deducts.get(idx, 0) + amt
            else:
                receipt_deduct += amt

    for idx, item in enumerate(items):
        if int(item["lineTotalAtomic"]) - item_deducts.get(idx, 0) < 0:
            negative_invariant_fail = True

    total_deducts = sum(item_deducts.values()) + receipt_deduct
    reconciled = item_sum - total_deducts
    if reconciled < 0:
        negative_invariant_fail = True

    # Diagnostic pairwise multiplication check (strictly read-only, never mutates printed prices!).
    mul_checked = 0
    mul_exact = 0
    mul_package_ok = 0
    for item in items:
        if item["quantity"] is not None and item["unitPriceAtomic"] is not None:
            mul_checked += 1
            q = Decimal(item["quantity"])
            u = Decimal(item["unitPriceAtomic"])
            expected_atomic = int((q * u).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            actual_atomic = int(item["lineTotalAtomic"])
            diff = abs(expected_atomic - actual_atomic)
            if diff == 0:
                mul_exact += 1
                mul_package_ok += 1
            elif diff <= max(100, int(actual_atomic * 0.005)):
                # Legitimate package-level rounding diagnostic (e.g., 0.666 * 1001 = 666.67 vs printed 666.00).
                mul_package_ok += 1

    unique_totals = list(dict.fromkeys(t["amountAtomic"] for t in totals))
    total_atomic = unique_totals[0] if len(unique_totals) == 1 else None
    balanced = bool(
        items
        and total_atomic is not None
        and unknown_discounts == 0
        and not negative_invariant_fail
        and reconciled == int(total_atomic)
    )

    return {
        "reconciledTotalAtomic": str(reconciled),
        "totalAtomic": total_atomic,
        "uniqueTotals": unique_totals,
        "accountingBalanced": balanced,
        "unknownDiscounts": unknown_discounts,
        "negativeInvariantFail": negative_invariant_fail,
        "mulChecked": mul_checked,
        "mulExact": mul_exact,
        "mulPackageOk": mul_package_ok,
    }


def _item_signature(assembled):
    return tuple(
        (i["description"], i["quantity"], i["unitPriceAtomic"], i["lineTotalAtomic"])
        for i in assembled["items"]
    )


def parse_spatial_receipt(
    regions,
    *,
    currency="ARS",
    scale=2,
    qr_total_atomic=None,
    ocr_min_score=0.60,
):
    """Parse raw OCR regions into an evidence-grounded Tier 0 receipt decision."""
    if not regions:
        return {
            "schemaVersion": "spatial-tier0.v1",
            "status": "needs_review",
            "documentKind": "unknown",
            "currency": currency,
            "scale": scale,
            "items": [],
            "discounts": [],
            "totalAtomic": None,
            "reconciledTotalAtomic": "0",
            "accountingBalanced": False,
            "qrMatched": None,
            "confidence": 0.0,
            "reasons": ["empty_input"],
            "geometry": {"angleDeg": 0.0, "angleDispersionDeg": 0.0, "regionCount": 0},
            "diagnostics": {},
            "provenance": {"logicalLines": []},
        }

    # Stage A: Polygon deskew, local-slope row chaining, header-free column inference.
    deskewed, geom_meta = _deskew_regions(regions)
    logical_lines, h_median = _chain_rows(deskewed)
    tokenized, col_info = _tokenize_and_infer_columns(logical_lines, scale=scale)
    geom_meta = {**geom_meta, "logicalLineCount": len(tokenized), "medianHeightPx": round(h_median, 2), **col_info}

    # Fast structural gate for payment-only vouchers (never fabricate purchase items).
    if any(ln["is_payment_only"] for ln in tokenized) and not any(ln["is_total"] for ln in tokenized):
        return {
            "schemaVersion": "spatial-tier0.v1",
            "status": "rejected_non_purchase",
            "documentKind": "payment_only",
            "currency": currency,
            "scale": scale,
            "items": [],
            "discounts": [],
            "totalAtomic": None,
            "reconciledTotalAtomic": "0",
            "accountingBalanced": False,
            "qrMatched": None,
            "confidence": 1.0,
            "reasons": ["payment_only"],
            "geometry": geom_meta,
            "diagnostics": {},
            "provenance": {"logicalLines": [{"lineId": ln["line_id"], "text": ln["text"], "regionIds": ln["region_ids"]} for ln in tokenized]},
        }

    # Stage B: Top-K Monotonic Viterbi Beam Search.
    beam = _viterbi_beam(tokenized, beam_width=5)
    if not beam:
        return {
            "schemaVersion": "spatial-tier0.v1",
            "status": "needs_review",
            "documentKind": "purchase",
            "currency": currency,
            "scale": scale,
            "items": [],
            "discounts": [],
            "totalAtomic": None,
            "reconciledTotalAtomic": "0",
            "accountingBalanced": False,
            "qrMatched": None,
            "confidence": 0.0,
            "reasons": ["no_valid_sequence"],
            "geometry": geom_meta,
            "diagnostics": {},
            "provenance": {"logicalLines": [{"lineId": ln["line_id"], "text": ln["text"], "regionIds": ln["region_ids"]} for ln in tokenized]},
        }

    # Stage C: Evaluate top-K beam hypotheses with exact accounting (never fabricate!).
    evaluated = []
    for v_score, path in beam:
        assembled = _assemble_hypothesis(tokenized, path, scale=scale)
        acct = _evaluate_accounting(assembled, scale=scale)
        evaluated.append({"viterbi_score": v_score, "assembled": assembled, "acct": acct, "sig": _item_signature(assembled)})

    top1_score = evaluated[0]["viterbi_score"]
    # Identify structurally distinct hypotheses that balance cleanly within a narrow structural margin.
    balanced_clean = [
        ev
        for ev in evaluated
        if ev["acct"]["accountingBalanced"]
        and not ev["assembled"]["orphan_money_lines"]
        and not ev["assembled"]["incomplete_items"]
        and not ev["assembled"]["ambiguous_money_lines"]
        and (top1_score - ev["viterbi_score"]) <= 6.0
    ]
    distinct_balanced_sigs = list(dict.fromkeys(ev["sig"] for ev in balanced_clean))
    ambiguous_reconciliation = len(distinct_balanced_sigs) > 1

    if balanced_clean and not ambiguous_reconciliation:
        # Promote exact-closing hypothesis only within narrow structural margin (tie-breaker safety).
        chosen = max(
            balanced_clean,
            key=lambda ev: (ev["acct"]["mulPackageOk"], ev["viterbi_score"]),
        )
    else:
        chosen = evaluated[0]

    assembled = chosen["assembled"]
    acct = chosen["acct"]
    reasons = []

    if geom_meta["angleDispersionDeg"] > 12.0:
        reasons.append("extreme_geometry")
    if not assembled["items"]:
        reasons.append("no_items")
    if assembled["incomplete_items"]:
        reasons.append("incomplete_item")
    if len(acct["uniqueTotals"]) == 0:
        reasons.append("missing_total")
    elif len(acct["uniqueTotals"]) > 1:
        reasons.append("ambiguous_total")
    if assembled["orphan_money_lines"]:
        reasons.append("orphan_money_line")
    if assembled["ambiguous_money_lines"]:
        reasons.append("ambiguous_money_format")
    if acct["unknownDiscounts"] > 0:
        reasons.append("unknown_discount_accounting")
    if acct["negativeInvariantFail"]:
        reasons.append("negative_amount_invariant")
    if acct["totalAtomic"] is not None and not acct["accountingBalanced"] and acct["unknownDiscounts"] == 0:
        reasons.append("total_mismatch")

    qr_matched = None
    if qr_total_atomic is not None:
        qr_expected = str(int(qr_total_atomic))
        qr_matched = (
            acct["totalAtomic"] == qr_expected and acct["reconciledTotalAtomic"] == qr_expected
        )
        if not qr_matched:
            reasons.append("qr_mismatch")

    min_num_score = min(assembled["numeric_scores"]) if assembled["numeric_scores"] else 0.0
    if assembled["numeric_scores"] and min_num_score < ocr_min_score:
        reasons.append("low_ocr_confidence")

    if ambiguous_reconciliation:
        reasons.append("ambiguous_reconciliation")

    status = "accepted" if not reasons else "needs_review"
    confidence = round(min(1.0, min_num_score) if status == "accepted" else min(0.49, min_num_score * 0.5), 4)

    return {
        "schemaVersion": "spatial-tier0.v1",
        "status": status,
        "documentKind": "purchase",
        "currency": currency,
        "scale": scale,
        "items": assembled["items"],
        "discounts": assembled["discounts"],
        "totalAtomic": acct["totalAtomic"],
        "totalRaw": assembled["totals"][0]["raw"] if len(acct["uniqueTotals"]) == 1 and assembled["totals"] else None,
        "subtotals": assembled["subtotals"],
        "taxEntries": assembled["tax_entries"],
        "tenderEntries": assembled["tender_entries"],
        "reconciledTotalAtomic": acct["reconciledTotalAtomic"],
        "accountingBalanced": acct["accountingBalanced"],
        "qrMatched": qr_matched,
        "confidence": confidence,
        "reasons": reasons,
        "geometry": geom_meta,
        "diagnostics": {
            "viterbiScore": round(chosen["viterbi_score"], 3),
            "beamCandidates": len(evaluated),
            "distinctBalancedHypotheses": len(distinct_balanced_sigs),
            "minNumericOcrScore": round(min_num_score, 4),
            "mulChecked": acct["mulChecked"],
            "mulExact": acct["mulExact"],
            "mulPackageOk": acct["mulPackageOk"],
            "orphanMoneyLines": assembled["orphan_money_lines"],
            "incompleteItems": assembled["incomplete_items"],
            "ambiguousMoneyLines": assembled["ambiguous_money_lines"],
        },
        "provenance": {
            "logicalLines": [
                {
                    "lineId": ln["line_id"],
                    "state": st,
                    "text": ln["text"],
                    "regionIds": ln["region_ids"],
                }
                for ln, st in zip(tokenized, assembled["path"])
            ]
        },
    }
