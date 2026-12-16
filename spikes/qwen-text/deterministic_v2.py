"""Deterministic post-processing for simplified receipt schema v2.

Extracts general discounts and totals directly from OCR lines, filters out
hallucinated accounting rows from LLM items, and reconstructs supporting
line_ids so v2 outputs can be scored against the frozen v1 evaluator.
"""
import re
from literal import LiteralItem, LiteralReceipt, supported_literal
from literal_v2 import SimplifiedLiteralItem, SimplifiedLiteralReceipt


# Matches printed Argentine/decimal numbers such as 0,00, 435,00, 3.751,00, 1250.50.
AMOUNT_TOKEN_RE = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})*,\d{2}|\d+[.,]\d{2})(?![\w.,])")
NOTE_LINE_RE = re.compile(r"^\s*(?:NOTA|NOTE|OBS|OBSERVACION)\s*:", re.IGNORECASE)
TOTAL_LINE_RE = re.compile(r"^\s*(?:IMPORTE\s+)?TOTAL(?:\s+A\s+PAGAR)?\b", re.IGNORECASE)
SUBTOTAL_LINE_RE = re.compile(r"^\s*SUB\s*-?\s*TOTAL\b", re.IGNORECASE)
DISCOUNT_LINE_RE = re.compile(r"^\s*DESCUENTO(?:\s+GENERAL)?\b", re.IGNORECASE)
UNREADABLE_RE = re.compile(r"\[ILEGIBLE\]", re.IGNORECASE)

NON_ITEM_EXACT_RE = re.compile(
    r"^\s*(?:"
    r"(?:IMPORTE\s+)?TOTAL(?:\s+A\s+PAGAR)?|"
    r"SUB\s*-?\s*TOTAL|"
    r"DESCUENTO(?:\s+GENERAL)?|"
    r"EFECTIVO|TARJETA(?:\s+(?:DEBITO|CREDITO))?|VUELTO|CAMBIO|"
    r"IVA(?:\s+\d+(?:[.,]\d+)?%?)?"
    r")\s*:?\s*$",
    re.IGNORECASE,
)


def is_accounting_or_note_line(line: str) -> bool:
    return bool(
        NOTE_LINE_RE.search(line)
        or TOTAL_LINE_RE.search(line)
        or SUBTOTAL_LINE_RE.search(line)
        or DISCOUNT_LINE_RE.search(line)
    )


def extract_totals_and_discounts(ocr_lines: list[str]) -> tuple[str | None, str | None]:
    """Deterministically extract (descuentos_raw, total_raw) from OCR lines."""
    descuentos_raw: str | None = None
    total_raw: str | None = None

    for line in ocr_lines:
        if NOTE_LINE_RE.search(line) or SUBTOTAL_LINE_RE.search(line):
            continue
        if DISCOUNT_LINE_RE.search(line):
            if UNREADABLE_RE.search(line):
                descuentos_raw = None
            else:
                matches = AMOUNT_TOKEN_RE.findall(line)
                if matches:
                    descuentos_raw = matches[-1]
            continue
        if TOTAL_LINE_RE.search(line):
            if UNREADABLE_RE.search(line):
                total_raw = None
            else:
                matches = AMOUNT_TOKEN_RE.findall(line)
                if matches:
                    total_raw = matches[-1]

    return descuentos_raw, total_raw


def is_non_item_description(description: str) -> bool:
    stripped = description.strip()
    if not stripped:
        return True
    if NOTE_LINE_RE.search(stripped):
        return True
    return bool(NON_ITEM_EXACT_RE.match(stripped))


def filter_non_item_rows(
    items: list[SimplifiedLiteralItem],
) -> tuple[list[SimplifiedLiteralItem], list[SimplifiedLiteralItem]]:
    kept: list[SimplifiedLiteralItem] = []
    dropped: list[SimplifiedLiteralItem] = []
    for item in items:
        if is_non_item_description(item.descripcion):
            dropped.append(item)
        else:
            kept.append(item)
    return kept, dropped


def _clean_numeric(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped or stripped.lower() == "null":
        return None
    return stripped


def reconstruct_line_ids(
    item: SimplifiedLiteralItem,
    ocr_lines: list[str],
    used_indices: set[int] | None = None,
) -> list[str]:
    """Reconstruct supporting OCR line_ids (1-indexed L#) without asking the LLM."""
    used = used_indices if used_indices is not None else set()
    candidates = [
        idx for idx, text in enumerate(ocr_lines)
        if not is_accounting_or_note_line(text)
    ]

    desc_norm = item.descripcion.strip().lower()
    raw_numbers = [
        value for value in (
            _clean_numeric(item.cantidad_raw),
            _clean_numeric(item.precio_unitario_raw),
            _clean_numeric(item.importe_raw),
        )
        if value is not None
    ]

    # Prefer unused lines first; fall back to any non-accounting line if needed.
    ordered_candidates = [idx for idx in candidates if idx not in used] + [
        idx for idx in candidates if idx in used
    ]

    desc_idx: int | None = None
    for idx in ordered_candidates:
        if desc_norm and desc_norm in ocr_lines[idx].lower():
            desc_idx = idx
            break

    matched_indices: list[int] = []
    if desc_idx is not None:
        matched_indices.append(desc_idx)

    # Check if all numeric values already appear on desc_idx; if not, check immediate next candidate line.
    def missing_numbers(indices: list[int]) -> list[str]:
        combined = " ".join(ocr_lines[i] for i in indices)
        return [num for num in raw_numbers if not supported_literal(num, combined)]

    if desc_idx is not None and missing_numbers(matched_indices):
        next_idx = desc_idx + 1
        if next_idx in candidates and next_idx not in matched_indices:
            next_text = ocr_lines[next_idx]
            if any(supported_literal(num, next_text) for num in missing_numbers(matched_indices)):
                matched_indices.append(next_idx)

    # Fallback when description did not match verbatim: match by numeric tokens.
    if not matched_indices and raw_numbers:
        best_idx: int | None = None
        best_hits = 0
        for idx in ordered_candidates:
            hits = sum(1 for num in raw_numbers if supported_literal(num, ocr_lines[idx]))
            if hits > best_hits:
                best_hits = hits
                best_idx = idx
        if best_idx is not None:
            matched_indices.append(best_idx)

    matched_indices = sorted(set(matched_indices))
    used.update(matched_indices)
    return [f"L{idx + 1}" for idx in matched_indices]


def assemble_literal_receipt(
    simplified: SimplifiedLiteralReceipt,
    ocr_lines: list[str],
) -> tuple[LiteralReceipt, dict]:
    """Convert SimplifiedLiteralReceipt + OCR lines into a full v1 LiteralReceipt."""
    kept, dropped = filter_non_item_rows(simplified.items)
    if not kept:
        raise ValueError("no_product_items_after_filter")

    used_indices: set[int] = set()
    literal_items: list[LiteralItem] = []
    for item in kept:
        line_ids = reconstruct_line_ids(item, ocr_lines, used_indices)
        literal_items.append(
            LiteralItem(
                descripcion=item.descripcion,
                cantidad_raw=item.cantidad_raw,
                precio_unitario_raw=item.precio_unitario_raw,
                importe_raw=item.importe_raw,
                line_ids=line_ids,
            )
        )

    descuentos_raw, total_raw = extract_totals_and_discounts(ocr_lines)
    receipt = LiteralReceipt(
        items=literal_items,
        descuentos_raw=descuentos_raw,
        total_raw=total_raw,
    )
    diagnostics = {
        "dropped_non_items": [item.model_dump() for item in dropped],
        "deterministic_descuentos_raw": descuentos_raw,
        "deterministic_total_raw": total_raw,
    }
    return receipt, diagnostics
