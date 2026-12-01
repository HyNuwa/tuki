"""Deterministic, explicitly simulated Argentine transactions and pre-variant groups."""

from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import random

from receipt_lab.workspace import LabError, encoded


RECIPE = Path(__file__).resolve().parents[1] / "recipes/ar_core.json"
PRODUCTS = ("LCHE ENT 1L", "YERBA MATE", "PAN GENERICO", "GALLETITAS SURT", "AZUCAR 1KG", "ACEITE GIRASOL 900ML")


def money(value):
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def printed_money(value):
    return format(Decimal(value), ",.2f").replace(",", "_").replace(".", ",").replace("_", ".")


def build_plan(count, seed):
    if type(count) is not int or count < 20 or count % 2 or type(seed) is not int:
        raise LabError("invalid_generation_arguments", 2)
    if count > 100:
        raise LabError("scale_up_not_validated", 5)
    recipe = json.loads(RECIPE.read_bytes())
    namespace = hashlib.sha256(encoded({"recipe": recipe, "seed": seed})).hexdigest()[:12]
    plan = []
    train_index = 0
    for index in range(count // 2):
        slot = index % 10
        split = "train" if slot < 8 else "dev" if slot == 8 else "test"
        if split == "train":
            family = recipe["train_families"][train_index % len(recipe["train_families"])]
            train_index += 1
        else:
            family = recipe[split + "_families"][0]
        rng = random.Random(f"{seed}:{index}")
        items = []
        for item_index in range(6 if index % 10 == 7 else 2):
            weighted = family == "weighted" and item_index == 0
            quantity = Decimal("0.750") if weighted else Decimal(1 + (index + item_index) % 3)
            gross = Decimal(rng.randrange(600, 4300)) + Decimal(rng.choice((0, 25, 50, 75))) / 100
            discount = Decimal("200") if family == "promotions" and item_index == 0 else Decimal(0)
            price = gross - discount
            if index == 0 and item_index == 0:
                price = gross = Decimal(0)
            items.append({"description": "MANZANA A GRANEL" if weighted else PRODUCTS[(index + item_index) % len(PRODUCTS)],
                          "quantity": str(quantity), "purchase_unit": "kg" if weighted else "unidad",
                          "gross_unit_price": money(gross), "included_unit_discount": money(discount),
                          "unit_price": money(price), "line_amount": money(quantity * price),
                          "print_quantity": not (index % 9 == 0 and item_index == 0),
                          "print_unit_price": not (index % 11 == 0 and item_index == 0)})
        adjustment = Decimal("50") if family == "promotions" else Decimal(0)
        total = sum((Decimal(item["line_amount"]) for item in items), Decimal(0)) - adjustment
        voucher = index % 19 == 18
        transaction = {"items": [] if voucher else items, "general_discount": money(adjustment),
                       "total": "1200.00" if voucher else money(total),
                       "document_kind": "payment_only" if voucher else "purchase", "simulated": True}
        for variant in recipe["variants"]:
            plan.append({"sample_id": f"s{index + 1:04d}-{variant}", "group_id": f"{namespace}-g{index + 1:04d}",
                         "family": family, "split": split, "variant": variant, "case_index": index,
                         "seed": seed, "transaction": transaction})
    return plan


def generate(workspace, count, seed, font_path):
    from receipt_lab.render import render, font_identity
    from receipt_lab.workspace import publish_run, read_workspace, run_location

    plan = build_plan(count, seed)
    read_workspace(workspace)
    identity = font_identity(font_path)
    config = {"recipe_sha256": hashlib.sha256(RECIPE.read_bytes()).hexdigest(), "count": count,
              "seed": seed, "font": identity,
              "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "renderer_sha256": hashlib.sha256(Path(__file__).with_name("render.py").read_bytes()).hexdigest()}
    run_id = "gen-" + hashlib.sha256(encoded(config)).hexdigest()[:20]
    if run_location(workspace, run_id).exists():
        raise LabError("destination_exists", 3)
    payloads = {"plan.json": encoded({"config": config, "samples": plan})}
    for sample in plan:
        png, trace = render(sample, font_path)
        payloads[f"images/{sample['sample_id']}.png"] = png
        payloads[f"traces/{sample['sample_id']}.json"] = encoded(trace)
    publish_run(workspace, run_id, payloads)
    return {"status": "generated", "run_id": run_id, "images": len(plan), "groups": count // 2}
