"""Deterministic Tier 0 projector from spatial_parser output to production ticket.v1 + tier0 envelope.

Enforces ADR 0007 and ticket-pipeline.md rev. 2 non-fabrication rules:
- Every emitted field is taken literally from observed E4 OCR text (never invented).
- Header/metadata projection reads only Viterbi-segmented HEADER/SUBTOTAL/TAX_INFO/TENDER/FOOTER zones.
- Never mistakes "Inicio de Actividades" date for the receipt transaction date.
- Maps all Tier 0 abstention codes to packages/domain Tier0BlockingReason literals.
"""

import re

from tuki_ocr.spatial_parser import parse_spatial_receipt


_CUIT_LABELED_RE = re.compile(r"\bC\.?U\.?I\.?T\.?\s*(?:NRO\.?|N°)?\s*:?\s*(\d{2}[\s-]?\d{7,8}[\s-]?\d)\b", re.I)
_CUIT_RAW_RE = re.compile(r"\b((?:20|23|24|27|30|33|34)-\d{7,8}-\d)\b")
_LEGAL_SUFFIX_RE = re.compile(r"\b(?:S\.A\.S?\.|S\.R\.L\.|S\.C\.A\.|S\.L\.|CICSA|COOP\.?)(?![A-Za-z])", re.I)
_NON_MERCHANT_HDR_RE = re.compile(
    r"\b(?:C\.?U\.?I\.?T|C\.?U\.?I\.?L|ING\.?\s*BRUTOS|IIBB|INICIO\s+(?:DE\s+)?ACT|IVA\s+RESP|RESP\.?\s*INSCRIPTO|"
    r"MONOTRIBUTO|CONSUMIDOR\s+FINAL|FACTURA|TIQUE|TICKET|ORIGINAL|FECHA|HORA|NRO\.?\s*(?:COMP|TIENDA|CAJA|TICKET|TERM|TRAN)|"
    r"CAJA|CAJERO|USUARIO|PTO\.?\s*VTA|DOM\.?\s*(?:COM|LEGAL)|DOMICILIO|DIR\.?:|TEL\.?:|FAX|DNI|COND\.?\s*VENTA|PAGO:|CLIENTE)\b",
    re.I,
)
_ADDRESS_PREFIX_RE = re.compile(r"^(?:DOM\.?\s*COM\.?|DOMICILIO|DIR\.?)\s*:?\s*", re.I)
_ADDRESS_CUE_RE = re.compile(
    r"(?:DOM\.?\s*COM|DOMICILIO|DIR\.?:|\bAV\.?\s+[A-ZÁÉÍÓÚÑ]|\bCALLE\s+\w|\bRUTA\s+\d|\bCP\s*:?\s*\d{4}\b)",
    re.I,
)
_ADDRESS_EXCLUSION_RE = re.compile(
    r"\b(?:CUIT|IIBB|INICIO\s+(?:DE\s+)?ACT|FECHA|HORA|NRO\.?\s*(?:COMP|TIENDA|CAJA|TICKET|TERM|TRAN)|CAJERO|DNI|TEL\.?:|FACTURA|TIQUE|DOM\.?\s*LEGAL)\b",
    re.I,
)
_INICIO_ACT_RE = re.compile(r"\bINICIO\s+(?:DE\s+)?ACT", re.I)
_DOC_TYPE_LETTER_RE = re.compile(
    r"\b(TIQUE\s+FACTURA|TICKET\s+FACTURA|FAC\.?\s*ELEC\.?|FACTURA|TIQUE|TICKET)\s*[\"'*°]?\s*([ABC])\b",
    re.I,
)
_DOC_TYPE_ONLY_RE = re.compile(r"\b(TIQUE\s+FACTURA|TICKET\s+FACTURA|FACTURA|TIQUE|TICKET)\b", re.I)
_INVOICE_NUM_RE = re.compile(r"(?<!\d)(\d{4,5})-(\d{7,8})(?!\d)")
_INVOICE_PREFIX_EXCL_RE = re.compile(r"(?:CUIT|CUIL|IIBB|ING\.?\s*BRUTOS|CM|TEL)\s*:?\s*$", re.I)
_DATE_RE = re.compile(r"\b(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))\b")
_TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?\b")
_CAE_RE = re.compile(r"\bC\.?A\.?E\.?A?\s*:?\s*(\d{14})\b", re.I)
_TENDER_SKIP_RE = re.compile(
    r"\b(?:VUELTO|CAMBIO|CUOTAS|CANT\.?\s*CUOTAS|SUMA\s+DE\s+SUS\s+PAGOS|RECIBI|DEVOLUCI[OÓ]|CHANGE|TARJETA\s+FIDELIDAD)\b",
    re.I,
)

# Exact mapping from spatial_parser internal reasons -> packages/domain Tier0BlockingReason literals.
_REASON_TO_DOMAIN = {
    "payment_only": "no_es_compra",
    "unknown_discount_accounting": "descuento_ambiguo",
    "orphan_money_line": "monto_huerfano",
    "ambiguous_money_format": "formato_moneda_ambiguo",
    "ambiguous_total": "total_duplicado",
    "low_ocr_confidence": "baja_confianza_numerica",
    "no_valid_sequence": "secuencia_invalida",
    "empty_input": "secuencia_invalida",
    "incomplete_item": "item_incompleto",
    "no_items": "item_incompleto",
    "missing_total": "item_incompleto",
    "ambiguous_reconciliation": "reconciliacion_ambigua",
    "extreme_geometry": "geometria_extrema",
}


def _format_atomic_like(atomic: int, reference_raw: str | None, scale: int = 2) -> str:
    """Format an exact integer atomic sum using the receipt's observed decimal delimiter."""
    sep = "." if (reference_raw and "." in reference_raw and "," not in reference_raw) else ","
    factor = 10 ** scale
    whole = atomic // factor
    frac = atomic % factor
    if scale == 0:
        return str(whole)
    return f"{whole}{sep}{frac:0{scale}d}"


def _extract_header_metadata(logical_lines: list[dict]) -> tuple[dict, dict]:
    header_lines = [ln["text"] for ln in logical_lines if ln.get("state") == "HEADER"]
    footer_lines = [ln["text"] for ln in logical_lines if ln.get("state") in ("FOOTER", "TENDER", "POST_TAX_INFO")]

    comercio = {"razon_social": "", "id_fiscal": "", "domicilio": ""}
    comprobante = {
        "tipo": "",
        "letra": "",
        "punto_venta": "",
        "numero": "",
        "fecha": "",
        "hora": "",
        "codigo_autorizacion": "",
    }

    # 1. Fiscal ID (CUIT) — prefer labeled CUIT in header, then raw CUIT pattern.
    for text in header_lines:
        m = _CUIT_LABELED_RE.search(text)
        if m:
            comercio["id_fiscal"] = m.group(1).strip()
            break
    if not comercio["id_fiscal"]:
        for text in header_lines:
            m = _CUIT_RAW_RE.search(text)
            if m:
                comercio["id_fiscal"] = m.group(1).strip()
                break

    # 2. Merchant name — prefer legal entity line (S.A., S.R.L., etc.), else top non-metadata line.
    for text in header_lines[:8]:
        if _LEGAL_SUFFIX_RE.search(text) and not _CUIT_LABELED_RE.search(text):
            comercio["razon_social"] = text.strip()
            break
    if not comercio["razon_social"]:
        for text in header_lines[:5]:
            clean = text.strip()
            if len(clean) >= 3 and re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{3,}", clean) and not _NON_MERCHANT_HDR_RE.search(clean):
                comercio["razon_social"] = clean
                break

    # 3. Merchant address (never legal/HQ if commercial address exists, never metadata lines).
    for text in header_lines:
        if _ADDRESS_EXCLUSION_RE.search(text):
            continue
        if _ADDRESS_CUE_RE.search(text):
            cleaned = _ADDRESS_PREFIX_RE.sub("", text.strip()).strip()
            if cleaned and re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", cleaned):
                comercio["domicilio"] = cleaned
                break

    # 4. Document type, letter, point-of-sale, number, date (skipping Inicio de Actividades!), time.
    for text in header_lines:
        if not comprobante["tipo"]:
            m_tl = _DOC_TYPE_LETTER_RE.search(text)
            if m_tl:
                comprobante["tipo"] = re.sub(r"\s+", " ", m_tl.group(1).strip()).upper()
                comprobante["letra"] = m_tl.group(2).upper()
            else:
                m_t = _DOC_TYPE_ONLY_RE.search(text)
                if m_t and not re.search(r"\bNRO\.?\s*TICKET\b", text, re.I):
                    comprobante["tipo"] = re.sub(r"\s+", " ", m_t.group(1).strip()).upper()

        if not comprobante["numero"]:
            for m_inv in _INVOICE_NUM_RE.finditer(text):
                prefix = text[max(0, m_inv.start() - 20) : m_inv.start()]
                if _INVOICE_PREFIX_EXCL_RE.search(prefix):
                    continue
                if m_inv.group(1) in ("901", "902", "917"):
                    continue
                comprobante["punto_venta"] = m_inv.group(1)
                comprobante["numero"] = m_inv.group(2)
                break

        if not comprobante["fecha"] and not _INICIO_ACT_RE.search(text):
            m_d = _DATE_RE.search(text)
            if m_d:
                comprobante["fecha"] = m_d.group(1)

        if not comprobante["hora"] and not _INICIO_ACT_RE.search(text):
            m_h = _TIME_RE.search(text)
            if m_h:
                hh = m_h.group(1).zfill(2)
                mm = m_h.group(2)
                ss = m_h.group(3)
                comprobante["hora"] = f"{hh}:{mm}:{ss}" if ss else f"{hh}:{mm}"

    # 5. Authorization code (CAE) from footer.
    for text in footer_lines + header_lines:
        m_cae = _CAE_RE.search(text)
        if m_cae:
            comprobante["codigo_autorizacion"] = m_cae.group(1)
            break

    return comercio, comprobante


def _build_physical_lines(regions: list[dict], logical_lines: list[dict]) -> list[dict]:
    """Build physical row OcrLines with exact per-span sub-boxes (characters) for E7 anchoring."""
    by_id: dict[str, dict] = {}
    for idx, reg in enumerate(regions):
        rid = str(reg.get("line_id") or f"R{idx}")
        by_id[rid] = reg

    used_ids: set[str] = set()
    lines_out: list[dict] = []
    for ln in logical_lines:
        rids = [rid for rid in ln.get("regionIds") or [] if rid in by_id]
        if not rids:
            continue
        used_ids.update(rids)
        parts: list[str] = []
        characters: list[dict] = []
        all_xs: list[float] = []
        all_ys: list[float] = []
        scores: list[float] = []
        cursor = 0
        for rid in rids:
            reg = by_id[rid]
            txt = str(reg.get("text") or "").strip()
            if not txt:
                continue
            if parts:
                cursor += 1  # single space separator
            start = cursor
            end = start + len(txt)
            cursor = end
            parts.append(txt)
            poly = reg.get("polygon") or reg.get("box")
            characters.append({"start": start, "end": end, "box": poly})
            for pt in poly:
                all_xs.append(float(pt[0]))
                all_ys.append(float(pt[1]))
            scores.append(max(0.0, min(1.0, float(reg.get("score", 1.0)))))
        if not parts or not all_xs:
            continue
        x0, x1 = round(min(all_xs), 2), round(max(all_xs), 2)
        y0, y1 = round(min(all_ys), 2), round(max(all_ys), 2)
        lines_out.append(
            {
                "line_id": str(ln["lineId"]),
                "text": " ".join(parts),
                "box": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                "score": round(sum(scores) / len(scores), 4),
                "characters": characters,
            }
        )

    # Defensive fallback: never silently drop any OCR region that wasn't clustered.
    next_idx = len(lines_out) + 1
    existing_ids = {ln["line_id"] for ln in lines_out}
    for idx, reg in enumerate(regions):
        rid = str(reg.get("line_id") or f"R{idx}")
        if rid in used_ids:
            continue
        txt = str(reg.get("text") or "").strip()
        poly = reg.get("polygon") or reg.get("box")
        if not txt or not poly:
            continue
        while f"L{next_idx}" in existing_ids:
            next_idx += 1
        lid = f"L{next_idx}"
        existing_ids.add(lid)
        next_idx += 1
        lines_out.append(
            {
                "line_id": lid,
                "text": txt,
                "box": poly,
                "score": round(max(0.0, min(1.0, float(reg.get("score", 1.0)))), 4),
                "characters": [{"start": 0, "end": len(txt), "box": poly}],
            }
        )
    return lines_out


def project_receipt_and_lines(
    regions: list[dict],
    *,
    country: str = "AR",
    currency: str = "ARS",
    scale: int = 2,
    ocr_min_score: float = 0.60,
) -> tuple[dict, list[dict]]:
    """Run Tier 0 spatial parser and project into ({ticket, tier0}, physical OcrLines)."""
    parsed = parse_spatial_receipt(
        regions,
        currency=currency,
        scale=scale,
        ocr_min_score=ocr_min_score,
    )
    logical_lines = parsed.get("provenance", {}).get("logicalLines", [])
    physical_lines = _build_physical_lines(regions, logical_lines)
    comercio, comprobante = _extract_header_metadata(logical_lines)

    # Project items literally (never fabricate quantity/unit price when absent).
    items_v1 = []
    for item in parsed.get("items", []):
        items_v1.append(
            {
                "descripcion": item.get("description") or "",
                "cantidad": item.get("quantityRaw") or "",
                "precio_unitario": item.get("unitPriceRaw") or "",
                "importe": item.get("lineTotalRaw") or "",
            }
        )

    # Project discounts: only deduct_from_items enters totales.descuentos; all discounts recorded in tier0.
    discounts_detail = []
    deduct_items = []
    info_summaries = []
    for disc in parsed.get("discounts", []):
        entry = {
            "alcance": disc["scope"],
            "etiqueta": disc.get("label") or "",
            "importe_raw": disc.get("amountRaw") or "",
            "importe_atomico": str(disc["amountAtomic"]),
            "contabilidad": disc["accounting"],
            "line_ids": list(disc.get("sourceLineIds") or disc.get("sourceRegionIds") or []),
        }
        if disc["scope"] == "item":
            entry["item_index"] = int(disc["itemIndex"])
        discounts_detail.append(entry)
        if disc["accounting"] == "deduct_from_items":
            deduct_items.append(disc)
        elif disc["accounting"] == "informational":
            info_summaries.append(disc)

    total_raw = parsed.get("totalRaw") or ""
    deduct_total_atomic = sum(int(d["amountAtomic"]) for d in deduct_items)
    if deduct_total_atomic == 0:
        descuentos_v1 = ""
    elif len(deduct_items) == 1 and deduct_items[0].get("amountRaw"):
        descuentos_v1 = deduct_items[0]["amountRaw"]
    else:
        # Prefer an observed matching informational summary raw token (e.g. "133.44") for E7 anchoring.
        matching_summary = next(
            (d.get("amountRaw") for d in info_summaries if int(d["amountAtomic"]) == deduct_total_atomic and d.get("amountRaw")),
            None,
        )
        descuentos_v1 = matching_summary or _format_atomic_like(deduct_total_atomic, total_raw, scale=scale)

    subtotals = parsed.get("subtotals") or []
    subtotal_v1 = subtotals[0]["raw"] if subtotals else ""

    impuestos_v1 = []
    for tax in parsed.get("taxEntries") or []:
        name = (tax.get("label") or "").strip(" :.-")
        amt = tax.get("raw") or ""
        if name and amt:
            impuestos_v1.append({"nombre": name, "importe": amt})

    pago_forma = ""
    for tender in parsed.get("tenderEntries") or []:
        raw_text = tender.get("rawText") or ""
        if _TENDER_SKIP_RE.search(raw_text):
            continue
        label = (tender.get("label") or "").strip(" :.-")
        if label:
            pago_forma = label
            break

    # Map Tier 0 blocking reasons to packages/domain Tier0BlockingReason literals (deduped, ordered).
    mapped_reasons = []
    for reason in parsed.get("reasons", []):
        mapped = _REASON_TO_DOMAIN.get(reason)
        if mapped and mapped not in mapped_reasons:
            mapped_reasons.append(mapped)

    status = parsed["status"]
    is_payment_only = parsed.get("documentKind") == "payment_only" or status == "rejected_non_purchase"
    if is_payment_only and "no_es_compra" not in mapped_reasons:
        mapped_reasons.insert(0, "no_es_compra")

    diag = parsed.get("diagnostics") or {}
    min_score = diag.get("minNumericOcrScore")
    if min_score is not None:
        min_score = max(0.0, min(1.0, float(min_score)))

    envelope = {
        "ticket": {
            "comercio": comercio,
            "comprobante": comprobante,
            "items": items_v1,
            "totales": {
                "subtotal": subtotal_v1,
                "descuentos": descuentos_v1,
                "impuestos": impuestos_v1,
                "total": total_raw,
            },
            "pago": {
                "forma": pago_forma,
            },
        },
        "tier0": {
            "version": parsed.get("schemaVersion", "spatial-tier0.v1"),
            "estado": status,
            "es_solo_pago": is_payment_only,
            "motivos_abstencion": mapped_reasons,
            "descuentos_detalle": discounts_detail,
            "min_confianza_numerica": min_score,
        },
    }
    return envelope, physical_lines


def extract_ticket_envelope(
    regions: list[dict],
    *,
    country: str = "AR",
    currency: str = "ARS",
    scale: int = 2,
    ocr_min_score: float = 0.60,
) -> dict:
    """Run Tier 0 spatial parser and deterministically project into {ticket, tier0} for packages/domain."""
    envelope, _lines = project_receipt_and_lines(
        regions,
        country=country,
        currency=currency,
        scale=scale,
        ocr_min_score=ocr_min_score,
    )
    return envelope
