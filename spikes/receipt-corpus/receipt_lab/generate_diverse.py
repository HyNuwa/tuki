"""Additive batched synthetic recipe; legacy generator and evidence stay intact."""

from decimal import Decimal
import hashlib
import json
from pathlib import Path
import random

from receipt_lab.generate import money
from receipt_lab.workspace import LabError, encoded

RECIPE = Path(__file__).resolve().parents[1] / "recipes/ar_diverse_v1.json"


def build_plan(count, seed, batch_index):
    if (type(count) is not int or not 20 <= count <= 100 or count % 2
            or type(seed) is not int or type(batch_index) is not int or not 0 <= batch_index < 12):
        raise LabError("invalid_diverse_generation_arguments", 2)
    recipe = json.loads(RECIPE.read_bytes())
    namespace = hashlib.sha256(encoded({"recipe": recipe, "seed": seed})).hexdigest()[:12]
    plan = []
    for local_index in range(count // 2):
        index = batch_index * 50 + local_index
        slot = index % 10
        split = "train" if slot < 8 else "dev" if slot == 8 else "test"
        family = (recipe["train_families"][(index // 10 * 8 + slot) % len(recipe["train_families"])]
                  if split == "train" else recipe[split + "_families"][0])
        rng = random.Random(f"ar-diverse.v1:{seed}:{index}")
        item_count = 6 if index % 47 == 46 else (1, 2, 2, 3)[index % 4]
        items = []
        for item_index in range(item_count):
            weighted = family == "weighted" and item_index == 0
            quantity = Decimal(rng.choice(("0.125", "0.500", "0.750", "1.250"))) if weighted else Decimal(rng.randrange(1, 5))
            gross = Decimal(rng.randrange(50000, 900000)) / 100
            discount = Decimal("200") if family == "promotions" and item_index == 0 else Decimal(0)
            price = gross - discount
            if index == 0 and item_index == 0:
                gross = price = Decimal(0)
            pool = recipe["weighted_products"] if weighted else recipe["products"]
            # Cycle the vocabulary independently of price randomness to guarantee coverage.
            description = pool[((index if weighted else index * 3) + item_index) % len(pool)]
            items.append({"description": description, "quantity": str(quantity),
                          "purchase_unit": "kg" if weighted else "unidad",
                          "gross_unit_price": money(gross), "included_unit_discount": money(discount),
                          "unit_price": money(price), "line_amount": money(quantity * price),
                          "print_quantity": not (index % 9 == 0 and item_index == 0),
                          "print_unit_price": not (index % 11 == 0 and item_index == 0)})
        adjustment = Decimal("50") if family == "promotions" else Decimal(0)
        voucher = index % 53 == 52
        transaction = {"items": [] if voucher else items, "general_discount": money(adjustment),
                       "total": "1200.00" if voucher else money(sum((Decimal(i["line_amount"]) for i in items), Decimal(0)) - adjustment),
                       "document_kind": "payment_only" if voucher else "purchase", "simulated": True}
        for variant in recipe["variants"]:
            plan.append({"sample_id": f"s{index + 1:05d}-{variant}",
                         "group_id": f"{namespace}-g{index + 1:05d}", "family": family,
                         "split": split, "variant": variant, "case_index": index,
                         "seed": seed, "transaction": transaction})
    return plan


def generate(workspace, count, seed, batch_index, font_path):
    from receipt_lab.render import render, font_identity
    from receipt_lab.workspace import publish_run, read_workspace, run_location

    plan = build_plan(count, seed, batch_index)
    read_workspace(workspace)
    identity = font_identity(font_path)
    config = {"recipe_id": "ar_diverse_v1", "recipe_sha256": hashlib.sha256(RECIPE.read_bytes()).hexdigest(),
              "count": count, "seed": seed, "batch_index": batch_index, "font": identity,
              "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "renderer_sha256": hashlib.sha256(Path(__file__).with_name("render.py").read_bytes()).hexdigest()}
    run_id = "gen-" + hashlib.sha256(encoded(config)).hexdigest()[:20]
    if run_location(workspace, run_id).exists():
        raise LabError("destination_exists", 3)
    payloads = {"plan.json": encoded({"config": config, "samples": plan})}
    for sample in plan:
        png, trace = render(sample, font_path)
        width, height = trace["image_size"]
        if sample["variant"] == "clean" and any(
                e["pointer"] is not None and not (0 <= e["bbox"][0] < e["bbox"][2] <= width
                                                  and 0 <= e["bbox"][1] < e["bbox"][3] <= height)
                for e in trace["elements"]):
            raise LabError("render_field_out_of_bounds", 4)
        payloads[f"images/{sample['sample_id']}.png"] = png
        payloads[f"traces/{sample['sample_id']}.json"] = encoded(trace)
    publish_run(workspace, run_id, payloads)
    return {"status": "generated", "run_id": run_id, "images": len(plan),
            "groups": count // 2, "recipe": "ar_diverse_v1", "batch_index": batch_index}
