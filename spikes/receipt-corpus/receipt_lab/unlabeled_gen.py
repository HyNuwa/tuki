"""Additive label-free Argentine thermal receipt generator (ar_unlabeled_v1).

Produces realistic unlabeled POS thermal layouts and geometric perturbations without
modifying legacy ar_core / ar_diverse_v1 pinned artifacts or touching the reserved
101-receipt synthetic test split.
"""

from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
import json
import math
from pathlib import Path
import random

from receipt_lab.generate import money, printed_money
from receipt_lab.workspace import LabError, encoded

RECIPE = Path(__file__).resolve().parents[1] / "recipes/ar_unlabeled_v1.json"

FAMILIES = (
    "one_line_right",
    "two_line_qty_first",
    "two_line_desc_first",
    "wrapped_desc",
    "tabular_cols",
    "promo_vat_tender",
    "weighted_package",
    "negative_control",
)


def _money_str(value: Decimal) -> str:
    return money(value)


def _printed_ar(value_str: str) -> str:
    return printed_money(value_str)


def _printed_qty(qty_str: str) -> str:
    return qty_str.replace(".", ",")


def _atomic_int(value_str: str, scale: int = 2) -> int:
    q = Decimal(value_str).quantize(Decimal(10) ** (-scale), rounding=ROUND_HALF_UP)
    return int((q * (10**scale)).to_integral_exact())


def _canonical_qty(qty_str: str) -> str:
    d = Decimal(qty_str).normalize()
    text = format(d, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def build_unlabeled_plan(count=32, seed=42, batch_index=0):
    """Build deterministic unlabeled Argentine thermal receipt plans (train/dev only)."""
    if (
        type(count) is not int
        or not 16 <= count <= 100
        or count % 2
        or type(seed) is not int
        or type(batch_index) is not int
        or not 0 <= batch_index < 20
    ):
        raise LabError("invalid_unlabeled_generation_arguments", 2)

    recipe = json.loads(RECIPE.read_bytes())
    namespace = hashlib.sha256(encoded({"recipe": recipe, "seed": seed})).hexdigest()[:12]
    merchants = recipe["merchants"]
    products = recipe["products"]
    wrapped_products = recipe["wrapped_products"]
    weighted_products = recipe["weighted_products"]

    plan = []
    num_groups = count // 2
    for local_index in range(num_groups):
        index = batch_index * 50 + local_index
        family = FAMILIES[index % len(FAMILIES)]
        # Strictly train/dev only; never emits or claims the reserved synthetic test split.
        split = "dev" if (index // len(FAMILIES)) % 2 == 1 or local_index >= num_groups // 2 else "train"
        rng = random.Random(f"ar-unlabeled.v1:{seed}:{index}")
        merchant = merchants[index % len(merchants)]
        invoice_num = f"{merchant['pv']}-{10000000 + index * 37 + rng.randrange(1, 30):08d}"
        date_str = f"{(index % 27) + 1:02d}/{(index % 11) + 1:02d}/2026"
        time_str = f"{8 + (index % 13):02d}:{(index * 7) % 60:02d}"
        cae = f"76{100000000000 + index * 9187 + rng.randrange(1, 500):012d}"

        if family == "negative_control" and (index // len(FAMILIES)) % 2 == 0:
            tx = {
                "document_kind": "payment_only",
                "simulated": True,
                "currency": "ARS",
                "scale": 2,
                "merchant": merchant,
                "invoice_num": invoice_num,
                "date": date_str,
                "time": time_str,
                "cae": cae,
                "items": [],
                "discounts": [],
                "tenders": [{"label": "MERCADO PAGO QR", "amount": "1200.00"}],
                "ley_27743": False,
                "iva_contenido": "0.00",
                "total": "1200.00",
            }
            for variant in recipe["variants"]:
                plan.append(
                    {
                        "sample_id": f"u{index + 1:05d}-{variant}",
                        "group_id": f"{namespace}-ug{index + 1:05d}",
                        "family": family,
                        "split": split,
                        "variant": variant,
                        "case_index": index,
                        "seed": seed,
                        "missing_total": False,
                        "expect_accept": False,
                        "expected_outcome": "rejected_non_purchase",
                        "transaction": tx,
                    }
                )
            continue

        missing_total = family == "negative_control"
        item_count = (
            rng.randrange(5, 8)
            if family == "weighted_package"
            else rng.randrange(2, 5)
            if family in ("promo_vat_tender", "tabular_cols")
            else rng.randrange(2, 4)
        )

        items = []
        discounts = []
        for item_idx in range(item_count):
            is_weighted = family == "weighted_package" and item_idx < 2
            is_pkg_rounding = family == "weighted_package" and item_idx == 0

            if is_pkg_rounding:
                # Exact EXTRACTOR-CONTRACT.md rev. 2 package-rounding control:
                # 0.666 kg * 1001.00 = 666.666, printed line total = 666.00 (two 0.333 packs).
                qty_dec = Decimal("0.666")
                unit_dec = Decimal("1001.00")
                line_dec = Decimal("666.00")
                desc = weighted_products[index % len(weighted_products)]
                wrapped_lines = None
                purchase_unit = "kg"
            elif is_weighted:
                qty_dec = Decimal(rng.choice(("0.250", "0.500", "0.750", "1.250")))
                unit_dec = Decimal(rng.randrange(180000, 680000, 50)) / 100
                line_dec = (qty_dec * unit_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                desc = weighted_products[(index + item_idx) % len(weighted_products)]
                wrapped_lines = None
                purchase_unit = "kg"
            elif family == "wrapped_desc":
                pair = wrapped_products[(index + item_idx) % len(wrapped_products)]
                desc = f"{pair[0]} {pair[1]}"
                wrapped_lines = list(pair)
                qty_dec = Decimal(rng.randrange(1, 4))
                unit_dec = Decimal(rng.randrange(95000, 480000, 50)) / 100
                line_dec = (qty_dec * unit_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                purchase_unit = "unidad"
            else:
                desc = products[(index * 3 + item_idx * 5) % len(products)]
                wrapped_lines = None
                if family == "weighted_package" and item_idx == 2:
                    # Pack-size trap inside product name.
                    desc = ("GALL AGUA 3X100G", "HUEVOS X12", "HARINA 000 1KG", "GASEOSA COLA 1.5L")[index % 4]
                qty_dec = Decimal(1) if (family == "one_line_right" and item_idx % 2 == 0) else Decimal(rng.randrange(1, 5))
                unit_dec = Decimal(rng.randrange(65000, 520000, 50)) / 100
                line_dec = (qty_dec * unit_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                purchase_unit = "unidad"

            vat_tag = None
            if family in ("two_line_qty_first", "promo_vat_tender") and item_idx % 2 == 0:
                vat_tag = "(21,00)" if item_idx == 0 else "(10,50)"

            print_qty_unit = True
            if family == "one_line_right" and qty_dec == Decimal(1):
                print_qty_unit = False
            elif family == "wrapped_desc" and qty_dec == Decimal(1):
                print_qty_unit = False

            items.append(
                {
                    "description": desc,
                    "wrapped_lines": wrapped_lines,
                    "quantity": str(qty_dec),
                    "quantity_canonical": _canonical_qty(str(qty_dec)),
                    "purchase_unit": purchase_unit,
                    "unit_price": _money_str(unit_dec),
                    "unit_price_atomic": str(_atomic_int(_money_str(unit_dec))),
                    "line_amount": _money_str(line_dec),
                    "line_amount_atomic": str(_atomic_int(_money_str(line_dec))),
                    "print_qty_unit": print_qty_unit,
                    "vat_rate_tag": vat_tag,
                    "package_rounding": is_pkg_rounding,
                }
            )

            if family == "promo_vat_tender" and item_idx == 0:
                # Item-level deduct_from_items discount.
                disc_amt = min(Decimal("300.00"), (line_dec / Decimal(4)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                discounts.append(
                    {
                        "scope": "item",
                        "item_index": 0,
                        "label": "BONIF PROMO",
                        "amount": _money_str(disc_amt),
                        "amount_atomic": str(_atomic_int(_money_str(disc_amt))),
                        "accounting": "deduct_from_items",
                    }
                )
            elif family == "promo_vat_tender" and item_idx == 1:
                # Already included discount (must NOT be deducted again).
                inc_amt = Decimal("150.00")
                discounts.append(
                    {
                        "scope": "item",
                        "item_index": 1,
                        "label": "AHORRO YA INCLUIDO",
                        "amount": _money_str(inc_amt),
                        "amount_atomic": str(_atomic_int(_money_str(inc_amt))),
                        "accounting": "already_in_items",
                    }
                )

        if family == "promo_vat_tender":
            rcpt_disc = Decimal("250.00")
            discounts.append(
                {
                    "scope": "receipt",
                    "item_index": None,
                    "label": "DESCUENTO PROMO",
                    "amount": _money_str(rcpt_disc),
                    "amount_atomic": str(_atomic_int(_money_str(rcpt_disc))),
                    "accounting": "deduct_from_items",
                }
            )
            total_savings = sum((Decimal(d["amount"]) for d in discounts), Decimal(0))
            discounts.append(
                {
                    "scope": "receipt",
                    "item_index": None,
                    "label": "USTED AHORRO",
                    "amount": _money_str(total_savings),
                    "amount_atomic": str(_atomic_int(_money_str(total_savings))),
                    "accounting": "informational",
                }
            )

        gross_sum = sum((Decimal(i["line_amount"]) for i in items), Decimal(0))
        deduct_sum = sum((Decimal(d["amount"]) for d in discounts if d["accounting"] == "deduct_from_items"), Decimal(0))
        total_dec = gross_sum - deduct_sum
        iva_contenido = (total_dec * Decimal("21") / Decimal("121")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        # Realistic Argentine tenders (split tenders on promo_vat_tender, cash + change otherwise).
        if family == "promo_vat_tender":
            part1 = (total_dec / Decimal(2)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            part2 = total_dec - part1
            tenders = [
                {"label": "EFECTIVO", "amount": _money_str(part1)},
                {"label": "MERCADO PAGO QR", "amount": _money_str(part2)},
            ]
        else:
            cash_paid = ((total_dec / Decimal("1000")).to_integral_value(rounding=ROUND_HALF_UP) + Decimal(1)) * Decimal("1000")
            if cash_paid < total_dec:
                cash_paid += Decimal("1000")
            change = cash_paid - total_dec
            tenders = [{"label": "EFECTIVO", "amount": _money_str(cash_paid)}]
            if change > 0:
                tenders.append({"label": "VUELTO", "amount": _money_str(change)})

        ley_27743 = family in ("promo_vat_tender", "two_line_qty_first", "weighted_package")
        tx = {
            "document_kind": "purchase",
            "simulated": True,
            "currency": "ARS",
            "scale": 2,
            "merchant": merchant,
            "invoice_num": invoice_num,
            "date": date_str,
            "time": time_str,
            "cae": cae,
            "items": items,
            "discounts": discounts,
            "subtotal": _money_str(gross_sum),
            "total": _money_str(total_dec),
            "total_atomic": str(_atomic_int(_money_str(total_dec))),
            "ley_27743": ley_27743,
            "iva_contenido": _money_str(iva_contenido),
            "tenders": tenders,
            "tabular_with_header": family == "tabular_cols" and ((index // len(FAMILIES)) % 2 == 0),
        }

        for variant in recipe["variants"]:
            plan.append(
                {
                    "sample_id": f"u{index + 1:05d}-{variant}",
                    "group_id": f"{namespace}-ug{index + 1:05d}",
                    "family": family,
                    "split": split,
                    "variant": variant,
                    "case_index": index,
                    "seed": seed,
                    "missing_total": missing_total,
                    "expect_accept": not missing_total,
                    "expected_outcome": "needs_review" if missing_total else "accepted",
                    "transaction": tx,
                }
            )
    return plan


def layout_document(sample):
    """Build logical positioned lines (column-aligned fragments) for an unlabeled AR receipt."""
    tx = sample["transaction"]
    family = sample["family"]
    merchant = tx["merchant"]
    lines = []

    def add_line(role, left_text, right_text=None, mid_cols=None):
        """Each logical line has 1..4 horizontal fragments (mimicking real OCR splits)."""
        frags = []
        if mid_cols:
            for col_x, text in mid_cols:
                frags.append({"col": col_x, "align": "left" if col_x < 0.5 else "right", "text": text})
            full = "  ".join(text for _, text in mid_cols)
        else:
            if left_text:
                frags.append({"col": 0.04, "align": "left", "text": left_text})
            if right_text:
                frags.append({"col": 0.96, "align": "right", "text": right_text})
            full = f"{left_text}   {right_text}".strip() if right_text else left_text
        lines.append({"role": role, "text": full, "fragments": frags})

    # Zone 1: Argentine fiscal header (strictly fictional/simulated).
    add_line("header", merchant["name"])
    add_line("header", f"CUIT: {merchant['cuit']}  {merchant['iva']}")
    add_line("header", merchant["address"])
    add_line("header", f"TIQUE FACTURA B  Nro {tx['invoice_num']}")
    add_line("header", f"FECHA {tx['date']}  HORA {tx['time']}  SIMULACION")
    add_line("sep", "------------------------------------------")

    if tx["document_kind"] == "payment_only":
        add_line("payment_only", "COMPROBANTE DE PAGO - NO ES COMPRA")
        add_line("payment_only", "NO VALIDO COMO FACTURA")
        add_line("tender", "MERCADO PAGO QR", _printed_ar(tx["total"]))
        add_line("footer", "OPERACION APROBADA - SIN VALOR FISCAL")
        return {"lines": lines, "family": family}

    # Optional column header on half of tabular_cols receipts.
    if tx.get("tabular_with_header"):
        add_line(
            "col_header",
            None,
            None,
            mid_cols=[(0.04, "CANT"), (0.14, "DESCRIPCION"), (0.72, "P.UNIT"), (0.96, "IMPORTE")],
        )

    item_discounts = {}
    for d in tx["discounts"]:
        if d["scope"] == "item":
            item_discounts.setdefault(d["item_index"], []).append(d)

    # Zone 2: Items (NO synthetic CANT / PRECIO UNIT / IMPORTE prefixes on item lines!).
    for idx, item in enumerate(tx["items"]):
        desc = item["description"]
        desc_display = f"{desc} {item['vat_rate_tag']}" if item.get("vat_rate_tag") else desc
        qty_p = _printed_qty(item["quantity"])
        unit_p = _printed_ar(item["unit_price"])
        amt_p = _printed_ar(item["line_amount"])
        unit_suffix = " kg" if item["purchase_unit"] == "kg" else ""

        if family == "one_line_right":
            if item["print_qty_unit"]:
                add_line("item_full", f"{qty_p} x {unit_p} {desc_display}", amt_p)
            else:
                add_line("item_full", desc_display, amt_p)
        elif family in ("two_line_qty_first", "promo_vat_tender", "weighted_package"):
            if item["print_qty_unit"]:
                add_line("item_qty_lead", f"{qty_p}{unit_suffix} x {unit_p}")
            add_line("item_full", desc_display, amt_p)
        elif family == "two_line_desc_first":
            add_line("item_desc_lead", desc_display)
            add_line("item_detail_trail", f"{qty_p}{unit_suffix} x {unit_p}", amt_p)
        elif family == "wrapped_desc":
            w1, w2 = item["wrapped_lines"]
            add_line("item_desc_lead", w1)
            if item["print_qty_unit"]:
                add_line("item_desc_cont", w2)
                add_line("item_detail_trail", f"{qty_p} x {unit_p}", amt_p)
            else:
                add_line("item_desc_cont", w2, amt_p)
        elif family == "tabular_cols":
            add_line(
                "item_tabular",
                None,
                None,
                mid_cols=[(0.04, qty_p), (0.14, desc_display[:22]), (0.72, unit_p), (0.96, amt_p)],
            )
        else:
            # negative_control purchase (missing_total) uses realistic two_line_desc_first
            add_line("item_desc_lead", desc_display)
            add_line("item_detail_trail", f"{qty_p} x {unit_p}", amt_p)

        for d in item_discounts.get(idx, []):
            add_line("item_disc", d["label"], f"-{_printed_ar(d['amount'])}")

    # Zone 3: Summary / discounts / Ley 27.743 / TOTAL.
    add_line("sep", "------------------------------------------")
    receipt_deducts = [d for d in tx["discounts"] if d["scope"] == "receipt" and d["accounting"] == "deduct_from_items"]
    receipt_infos = [d for d in tx["discounts"] if d["scope"] == "receipt" and d["accounting"] == "informational"]

    if receipt_deducts or family in ("promo_vat_tender", "weighted_package"):
        add_line("subtotal", "SUBTOTAL", _printed_ar(tx["subtotal"]))
    for d in receipt_deducts:
        add_line("receipt_disc", d["label"], f"-{_printed_ar(d['amount'])}")

    if not sample["missing_total"]:
        add_line("total", "TOTAL", _printed_ar(tx["total"]))

        # Zone 4: Tenders / payment.
        for tender in tx["tenders"]:
            add_line("tender", tender["label"], _printed_ar(tender["amount"]))
        for d in receipt_infos:
            add_line("info_disc", d["label"], _printed_ar(d["amount"]))

        # Ley 27.743 / ARCA RG 5614/2024 transparency block (traps naive parsers!).
        if tx.get("ley_27743"):
            add_line("tax_info", "TRANSPARENCIA FISCAL LEY 27.743")
            add_line("tax_info", "IVA CONTENIDO:", f"$ {_printed_ar(tx['iva_contenido'])}")
            add_line("tax_info", "OTROS IMP. NAC. IND.:", "$ 0,00")

        # Zone 5: Fiscal footer.
        add_line("footer", f"CAE: {tx['cae']}  VTO: 28/12/2026")
        add_line("footer", "GRACIAS POR SU COMPRA")

    return {"lines": lines, "family": family}


def _perturbation_params(sample):
    if sample["variant"] != "perturbed":
        return {"angle_deg": 0.0, "curl_amp_px": 0.0, "curl_freq": 1.0, "contrast": 1.0, "perspective": 0.0}
    rng = random.Random(f"perturb:{sample['seed']}:{sample['case_index']}")
    sign = -1.0 if sample["case_index"] % 2 == 0 else 1.0
    angle_deg = round(sign * rng.uniform(1.8, 3.8), 2)
    curl_amp_px = round(rng.uniform(2.5, 5.5), 2)
    curl_freq = round(rng.uniform(0.8, 1.4), 2)
    contrast = round(rng.uniform(0.76, 0.90), 2)
    perspective = round(rng.uniform(0.015, 0.035), 4)
    return {
        "angle_deg": angle_deg,
        "curl_amp_px": curl_amp_px,
        "curl_freq": curl_freq,
        "contrast": contrast,
        "perspective": perspective,
    }


def _transform_point(x, y, cx, cy, width, params):
    """Apply sinusoidal curl + rigid rotation around receipt center."""
    # Paper curl: vertical wave as a function of horizontal position.
    if params["curl_amp_px"]:
        y = y + params["curl_amp_px"] * math.sin(math.pi * params["curl_freq"] * (x / max(1.0, width)))
    rad = math.radians(params["angle_deg"])
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    dx, dy = x - cx, y - cy
    return [round(cx + dx * cos_a - dy * sin_a, 2), round(cy + dx * sin_a + dy * cos_a, 2)]


def synthetic_ocr_regions(sample, *, shuffle=True):
    """Generate exact 4-point OCR polygon regions directly from layout + geometry transform.

    Allows deterministic unit/stress tests of Stage A-C without running neural OCR.
    """
    doc = layout_document(sample)
    params = _perturbation_params(sample)
    width = 720.0
    margin_x = 50.0
    inner_w = width - 2 * margin_x
    char_w = 13.2
    line_h = 24.0
    row_step = 36.0
    pad_y = 60.0
    total_h = pad_y * 2 + row_step * max(1, len(doc["lines"]))
    cx, cy = width / 2.0, total_h / 2.0

    regions = []
    y = pad_y
    for line in doc["lines"]:
        if line["role"] == "sep":
            y += row_step * 0.7
            continue
        for frag in line["fragments"]:
            text = frag["text"]
            w = max(char_w, len(text) * char_w)
            if frag["align"] == "right":
                x1 = margin_x + inner_w * frag["col"]
                x0 = max(margin_x, x1 - w)
            else:
                x0 = margin_x + inner_w * frag["col"]
                x1 = min(width - margin_x, x0 + w)
            y0, y1 = y, y + line_h
            poly = [
                _transform_point(x0, y0, cx, cy, width, params),
                _transform_point(x1, y0, cx, cy, width, params),
                _transform_point(x1, y1, cx, cy, width, params),
                _transform_point(x0, y1, cx, cy, width, params),
            ]
            regions.append({"text": text, "score": 0.96 if sample["variant"] == "clean" else 0.91, "polygon": poly})
        y += row_step

    if shuffle:
        rng = random.Random(f"shuffle:{sample['seed']}:{sample['case_index']}:{sample['variant']}")
        rng.shuffle(regions)

    return regions, {
        "width": int(width),
        "height": int(total_h),
        **params,
    }


def render_unlabeled(sample, font_path):
    """Render a realistic Argentine thermal receipt PNG (<= 4 MP) and geometry trace."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

    doc = layout_document(sample)
    params = _perturbation_params(sample)
    font_size = 24
    font = ImageFont.truetype(str(font_path), font_size)

    # Compute exact canvas size with generous margins so rotation never clips text.
    width = 760
    margin_x = 56
    inner_w = width - 2 * margin_x
    row_step = 36
    pad_y = 70
    height = pad_y * 2 + row_step * len(doc["lines"]) + 40
    if width * height > 3_950_000:
        raise LabError("render_exceeds_pixel_budget", 4)

    bg_color = (252, 252, 250) if sample["variant"] == "clean" else (244, 241, 236)
    ink_color = (18, 18, 22) if sample["variant"] == "clean" else (38, 38, 44)
    image = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(image)

    y = pad_y
    elements = []
    for line in doc["lines"]:
        for frag in line["fragments"]:
            text = frag["text"]
            text_w = draw.textlength(text, font=font)
            if frag["align"] == "right":
                x = int(margin_x + inner_w * frag["col"] - text_w)
            else:
                x = int(margin_x + inner_w * frag["col"])
            x = max(12, min(width - 12, x))
            bbox = list(draw.textbbox((x, y), text, font=font, anchor="lt"))
            draw.text((x, y), text, fill=ink_color, font=font, anchor="lt")
            elements.append({"role": line["role"], "text": text, "bbox": bbox})
        y += int(row_step * 0.72) if line["role"] == "sep" else row_step

    # Crop unused vertical slack while preserving rotation padding.
    final_h = min(height, y + pad_y)
    image = image.crop((0, 0, width, final_h))

    if sample["variant"] == "perturbed":
        # 1. Gentle vertical paper curl via Pillow MESH transform (no external deps needed).
        amp = params["curl_amp_px"]
        if amp:
            cols = 8
            step_x = width / cols
            mesh = []
            for c in range(cols):
                x0 = int(round(c * step_x))
                x1 = int(round((c + 1) * step_x))
                dy0 = amp * math.sin(math.pi * params["curl_freq"] * (x0 / width))
                dy1 = amp * math.sin(math.pi * params["curl_freq"] * (x1 / width))
                box = (x0, 0, x1, final_h)
                quad = (x0, -dy0, x0, final_h - dy0, x1, final_h - dy1, x1, -dy1)
                mesh.append((box, quad))
            image = image.transform(image.size, Image.Transform.MESH, mesh, resample=Image.Resampling.BICUBIC, fillcolor=bg_color)

        # 2. Rotation (expand=True preserves all receipt corners without clipping).
        if params["angle_deg"]:
            image = image.rotate(
                -params["angle_deg"],
                resample=Image.Resampling.BICUBIC,
                expand=True,
                fillcolor=bg_color,
            )

        # 3. Mild thermal contrast reduction + slight optical softness.
        image = ImageEnhance.Contrast(image).enhance(params["contrast"])
        image = image.filter(ImageFilter.GaussianBlur(radius=0.35))

    # Enforce strict <= 4 MP ceiling per pipeline_worker.py / PaddleOCR #17955 guardrail.
    if image.width * image.height > 3_800_000:
        scale = (3_800_000 / (image.width * image.height)) ** 0.5
        image = image.resize((max(2, int(image.width * scale)), max(2, int(image.height * scale))), Image.Resampling.LANCZOS)

    stream = io.BytesIO()
    image.save(stream, format="PNG", compress_level=6)
    trace = {
        "sample_id": sample["sample_id"],
        "family": sample["family"],
        "variant": sample["variant"],
        "image_size": [image.width, image.height],
        "perturbation": params,
        "elements": elements,
    }
    return stream.getvalue(), trace


def generate_unlabeled(workspace, count=32, seed=42, batch_index=0, font_path=None):
    """Render and immutably publish an ar_unlabeled_v1 run in an outside-Git workspace."""
    from receipt_lab.render import font_identity
    from receipt_lab.workspace import publish_run, read_workspace, run_location

    if font_path is None:
        raise LabError("missing_font_path", 2)
    plan = build_unlabeled_plan(count=count, seed=seed, batch_index=batch_index)
    read_workspace(workspace)
    identity = font_identity(font_path)
    config = {
        "recipe_id": "ar_unlabeled_v1",
        "recipe_sha256": hashlib.sha256(RECIPE.read_bytes()).hexdigest(),
        "count": count,
        "seed": seed,
        "batch_index": batch_index,
        "font": identity,
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    run_id = "unlabeled-" + hashlib.sha256(encoded(config)).hexdigest()[:20]
    if run_location(workspace, run_id).exists():
        raise LabError("destination_exists", 3)

    payloads = {"plan.json": encoded({"config": config, "samples": plan})}
    for sample in plan:
        png, trace = render_unlabeled(sample, font_path)
        payloads[f"images/{sample['sample_id']}.png"] = png
        payloads[f"traces/{sample['sample_id']}.json"] = encoded(trace)

    publish_run(
        workspace,
        run_id,
        payloads,
        metadata={
            "stage": "generate_unlabeled",
            "recipe_id": "ar_unlabeled_v1",
            "count": count,
            "seed": seed,
            "batch_index": batch_index,
        },
    )
    return {
        "status": "generated",
        "run_id": run_id,
        "images": len(plan),
        "groups": count // 2,
        "recipe": "ar_unlabeled_v1",
        "batch_index": batch_index,
    }


def build_long_receipt_sample(item_count=40, seed=42, variant="clean"):
    """Build one realistic tall Argentine thermal receipt (up to 40 items) for memory/latency stress."""
    if type(item_count) is not int or not 10 <= item_count <= 45:
        raise LabError("invalid_long_receipt_count", 2)
    recipe = json.loads(RECIPE.read_bytes())
    rng = random.Random(f"ar-unlabeled-long.v1:{seed}:{item_count}")
    merchant = recipe["merchants"][0]
    products = recipe["products"]

    items = []
    for i in range(item_count):
        desc = products[(i * 3 + seed) % len(products)]
        qty_dec = Decimal(1) if i % 3 == 0 else Decimal(rng.randrange(2, 5))
        unit_dec = Decimal(rng.randrange(55000, 480000, 50)) / 100
        line_dec = (qty_dec * unit_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        items.append(
            {
                "description": desc,
                "wrapped_lines": None,
                "quantity": str(qty_dec),
                "quantity_canonical": _canonical_qty(str(qty_dec)),
                "purchase_unit": "unidad",
                "unit_price": _money_str(unit_dec),
                "unit_price_atomic": str(_atomic_int(_money_str(unit_dec))),
                "line_amount": _money_str(line_dec),
                "line_amount_atomic": str(_atomic_int(_money_str(line_dec))),
                "print_qty_unit": qty_dec != Decimal(1),
                "vat_rate_tag": "(21,00)" if (i % 5 == 0 and qty_dec == Decimal(1)) else None,
                "package_rounding": False,
            }
        )

    total_dec = sum((Decimal(i["line_amount"]) for i in items), Decimal(0))
    iva_contenido = (total_dec * Decimal("21") / Decimal("121")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    tx = {
        "document_kind": "purchase",
        "simulated": True,
        "currency": "ARS",
        "scale": 2,
        "merchant": merchant,
        "invoice_num": f"{merchant['pv']}-10099940",
        "date": "16/12/2026",
        "time": "14:25",
        "cae": "76100000999940",
        "items": items,
        "discounts": [],
        "subtotal": _money_str(total_dec),
        "total": _money_str(total_dec),
        "total_atomic": str(_atomic_int(_money_str(total_dec))),
        "ley_27743": True,
        "iva_contenido": _money_str(iva_contenido),
        "tenders": [{"label": "DEBITO VISA", "amount": _money_str(total_dec)}],
        "tabular_with_header": False,
    }
    return {
        "sample_id": f"long{item_count:02d}-{variant}",
        "group_id": f"long-stress-{seed}",
        "family": "one_line_right",
        "split": "dev",
        "variant": variant,
        "case_index": 999,
        "seed": seed,
        "missing_total": False,
        "expect_accept": True,
        "expected_outcome": "accepted",
        "transaction": tx,
    }
