"""Conservative synthetic-only geometry alignment, not a general receipt parser."""

from collections import Counter
from decimal import Decimal
import hashlib
from pathlib import Path
import re
import subprocess

from receipt_lab.records import LiteralReceipt, content_hash, make_example
from literal import normalize_receipt, source_hashes
from receipt_lab.workspace import LabError, encoded, read_json, read_run, publish_run


FIELDS = (("descripcion", "product", "description"), ("cantidad_raw", "purchase_quantity", "quantity"),
          ("precio_unitario_raw", "unit_price", "unit_price"), ("importe_raw", "item_amount", "line_amount"))
NUMBER = re.compile(r"(?<![\w.,-])-?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?(?![\w.,])")


class Exclude(Exception):
    pass


def projection_safe(example):
    """Synthetic field allowlist only; never a general anonymization guarantee."""
    for line in example.input.ocr_lines:
        spans = [entry.span for entry in example.evidence if entry.line_id == line.line_id and entry.alignment == "supported"]
        if not spans:
            return False
        remaining = list(line.text)
        for start,end in spans:
            remaining[start:end] = " "*(end-start)
        remainder = re.sub(r"\b(?:PRECIO UNIT|PESO KG|CANTIDAD|DESCUENTO|IMPORTE|TOTAL|CANT|UNIT|IMP)\b","","".join(remaining))
        if remainder.strip():
            return False
    return True


def bounds(region):
    return [min(p[0] for p in region["polygon"]), min(p[1] for p in region["polygon"]),
            max(p[0] for p in region["polygon"]), max(p[1] for p in region["polygon"])]


def covers(region, box):
    l,t,r,b = bounds(region)
    x,y,z,w = box
    area = max(0, z-x) * max(0, w-y)
    overlap = max(0, min(r,z)-max(l,x)) * max(0, min(b,w)-max(t,y))
    return area > 0 and overlap / area >= 0.65


def align_observation(sample, trace, response, lineage):
    """Copy observed spans by printed geometry; oracle values only reject corruption."""
    result = {"sample_id": sample["sample_id"], "included": False, "reason": "payment_only"}
    transaction = sample["transaction"]
    if transaction["document_kind"] != "purchase":
        return result
    try:
        elements = [e for e in trace["elements"] if e["pointer"] is not None]
        indexed = {}
        for element in elements:
            indexed.setdefault(element["pointer"], []).append(element)
        fields = [(f"/items/{i}/{key}", role) for i in range(len(transaction["items"])) for key,role,_ in FIELDS]
        fields += [("/descuentos_raw", "general_discount"), ("/total_raw", "total")]
        regions = response["regions"]
        values, evidence, used = {}, [], set()
        for pointer, role in fields:
            printed = indexed.get(pointer, [])
            if len(printed) > 1:
                raise Exclude("multi_region_field")
            candidates = []
            if printed:
                box = printed[0]["bbox"]
                if box[2] <= trace["image_size"][0] and box[3] <= trace["image_size"][1]:
                    candidates = [(i,r) for i,r in enumerate(regions) if covers(r, box)]
            if not candidates:
                if role == "product":
                    raise Exclude("unreadable_product")
                values[pointer] = None
                evidence.append({"pointer": pointer, "role": role, "line_id": None, "span": None,
                                 "alignment": "abstained", "abstention_reason": "unreadable" if printed else "missing"})
                continue
            if len(candidates) != 1:
                raise Exclude("ambiguous_geometry")
            index, region = candidates[0]
            box = bounds(region)
            if box[3] - box[1] > trace["font_size"] * 1.8:
                raise Exclude("merged_rows")
            associated = [e for e in elements if covers(region, e["bbox"])]
            text = region["text"]
            if role == "product":
                if len(associated) != 1 or not text.strip():
                    raise Exclude("mixed_product_region")
                if text.strip() != printed[0]["text"]:
                    raise Exclude("unverified_product_text")
                start, end = len(text) - len(text.lstrip()), len(text.rstrip())
            else:
                if any(e["role"] == "product" for e in associated):
                    raise Exclude("cross_role_region")
                ordered = sorted(associated, key=lambda e:e["bbox"][0])
                if any(a["bbox"][2] > b["bbox"][0] for a,b in zip(ordered, ordered[1:])):
                    raise Exclude("overlapping_roles")
                tokens = list(NUMBER.finditer(text))
                if len(tokens) != len(ordered):
                    raise Exclude("ambiguous_numeric_tokens")
                position = [e["pointer"] for e in ordered].index(pointer)
                start, end = tokens[position].span()
            values[pointer] = text[start:end]
            used.add(index)
            evidence.append({"pointer":pointer,"role":role,"line_id":f"L{index+1}","span":[start,end],
                             "alignment":"supported","abstention_reason":None})
        target = {"items": [], "descuentos_raw": values["/descuentos_raw"], "total_raw": values["/total_raw"]}
        for i in range(len(transaction["items"])):
            prefix = f"/items/{i}/"
            item_lines = {e["line_id"] for e in evidence if e["pointer"].startswith(prefix) and e["line_id"]}
            target["items"].append({**{key:values[prefix+key] for key,_,_ in FIELDS},
                "line_ids":[f"L{j+1}" for j in sorted(used) if f"L{j+1}" in item_lines]})
        # Reuse the unchanged domain bridge. Never repair OCR using canonical truth.
        normalized = normalize_receipt(LiteralReceipt.model_validate(target))
        for i, (actual, gold) in enumerate(zip(normalized["items"], transaction["items"])):
            for key, _, source_key in FIELDS[1:]:
                normalized_key = {"cantidad_raw":"cantidad", "precio_unitario_raw":"precio_unitario", "importe_raw":"importe"}[key]
                value = actual[normalized_key]
                if target["items"][i][key] is not None and value is None:
                    raise Exclude("invalid_numeric_literal")
                if value is not None and Decimal(value) != Decimal(gold[source_key]):
                    raise Exclude("numeric_ocr_mismatch")
        for key,source_key in (("total","total"),("descuentos","general_discount")):
            if target[key+"_raw"] is not None and normalized[key] is None:
                raise Exclude("invalid_numeric_literal")
            if normalized[key] is not None and Decimal(normalized[key]) != Decimal(transaction[source_key]):
                raise Exclude("numeric_ocr_mismatch")
        lines = [{"line_id":f"L{i+1}","text":regions[i]["text"]} for i in sorted(used)]
        example = make_example({"schema_version":"lab-example.v1", "source_id":"ar-core-synthetic",
            "source_revision":"geometry-v1", "source_kind":"synthetic", "task":"extraction",
            "coverage":"fragment" if any(e["abstention_reason"] == "unreadable" for e in evidence) else "complete",
            "locale":"es-AR", "group_id":sample["group_id"], "template_family":sample["family"],
            "split":sample["split"], "input":{"ocr_lines":lines}, "target":target, "evidence":evidence,
            "label_origin":"synthetic_truth", "eligibility":{"included":True,"reason":"geometry_checked"},
            "privacy_profile":{"status":"reviewed_synthetic","profile_id":"ar-core-fields-v1"},
            "lineage":{**lineage,"ocr_sha256":content_hash(lines)}})
        if not projection_safe(example):
            raise Exclude("unreviewed_export_span")
        return {**result,"included":True,"reason":"geometry_checked","example":example.model_dump()}
    except Exclude as error:
        return {**result,"reason":str(error)}
    except (ValueError, ArithmeticError, subprocess.SubprocessError):
        return {**result,"reason":"normalization_failed"}


def align_run(workspace, ocr_run):
    from receipt_lab.ocr import parse_worker
    directory, manifest = read_run(workspace, ocr_run)
    if manifest["metadata"].get("stage") != "ocr":
        raise LabError("expected_ocr_run", 4)
    generation_id = manifest["metadata"]["generation_run"]
    generation, gen_manifest = read_run(workspace, generation_id)
    plan = {s["sample_id"]:s for s in read_json(generation / "plan.json")["samples"]}
    rows = []
    pin_sha = hashlib.sha256((directory / "pin.json").read_bytes()).hexdigest()
    for observation in read_json(directory / "observations.json"):
        sample_id = observation["sample_id"]
        chunk, chunk_manifest = read_run(workspace, observation["observation_run"])
        expected = gen_manifest["files"][f"images/{sample_id}.png"]["sha256"]
        if (chunk_manifest["metadata"]["input_sha256"] != expected
                or chunk_manifest["metadata"]["pin_sha256"] != pin_sha
                or chunk_manifest["metadata"]["status"] != observation["status"]):
            raise LabError("ocr_lineage_changed", 4)
        if observation["status"] != "ok":
            rows.append({"sample_id":sample_id,"included":False,"reason":"upstream_failed"})
            continue
        response = parse_worker((chunk / "response.json").read_bytes())
        trace_path = generation / f"traces/{sample_id}.json"
        trace = read_json(trace_path)
        if (response.get("status") != "ok" or trace["sample_id"] != sample_id
                or trace["image_size"] != [response["image"]["width"],response["image"]["height"]]):
            raise LabError("ocr_geometry_changed",4)
        rows.append(align_observation(plan[sample_id], trace, response,
            {"image_sha256":expected,"trace_sha256":hashlib.sha256(trace_path.read_bytes()).hexdigest(),
             "response_sha256":chunk_manifest["files"]["response.json"]["sha256"],
             "generation_sha256":content_hash(gen_manifest)}))
    report = {"observations":len(rows),"included":sum(r["included"] for r in rows),
              "reasons":dict(Counter(r["reason"] for r in rows)),"real_receipt_quality_claim":False}
    pin = {"ocr_manifest_sha256":content_hash(manifest),"align_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "normalizer_sha256":source_hashes(),"schema_sha256":content_hash(LiteralReceipt.model_json_schema())}
    run_id = "align-" + content_hash(pin)[:24]
    publish_run(workspace, run_id, {"examples.json":encoded(rows),"report.json":encoded(report),"pin.json":encoded(pin)},
                {"stage":"align","ocr_run":ocr_run,"generation_run":generation_id})
    return {"status":"aligned","run_id":run_id,**report}
