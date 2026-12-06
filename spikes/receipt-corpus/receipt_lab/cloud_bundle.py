"""Portable synthetic-only aggregation; never copies local source manifests."""
from collections import Counter
import hashlib
import json
from pathlib import Path

from receipt_lab.exports import checked_examples, validate_export, messages, INSTRUCTION
from receipt_lab.records import LiteralReceipt, content_hash
from receipt_lab.splits import check_partitions
from receipt_lab.workspace import LabError, checked_path, read_json, read_run, encoded, atomic_new

CLOUD = Path(__file__).resolve().parents[1] / "cloud"
MODEL = {"id": "Qwen/Qwen3.5-0.8B", "revision": "2fc06364715b967f1860aea9cf38778875588b17"}
TRAINING_FILES = {"train_adapter.py", "training_data.py", "train_config.json", "requirements-cloud.txt",
                  "model-files.json", "README-cloud.md", "contract.py", "validate_data.py"}


def create_data(exports, output):
    from cloud.contract import LiteralReceipt as PortableReceipt
    from cloud.validate_data import validate_data, PROMPT

    output = checked_path(output)
    if output.exists():
        raise LabError("destination_exists", 3)
    if not 1 <= len(exports) <= 13 or len(set(map(str, exports))) != len(exports):
        raise LabError("duplicate_or_excessive_exports", 4)
    if PortableReceipt.model_json_schema() != LiteralReceipt.model_json_schema() or PROMPT != INSTRUCTION:
        raise LabError("portable_contract_changed", 4)
    examples, origins, sources, exclusions, recipes = [], {}, [], Counter(), Counter()
    seen_exports = set()
    for name in exports:
        source = checked_path(name)
        if output.is_relative_to(source):
            raise LabError("output_overlaps_input", 3)
        validate_export(source)
        manifest = read_json(source / "manifest.json")
        export_sha = hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest()
        if export_sha in seen_exports:
            raise LabError("duplicate_export", 4)
        seen_exports.add(export_sha)
        _, alignment = read_run(manifest["workspace"], manifest["alignment_run"])
        if "ocr_run" not in alignment["metadata"]:
            raise LabError("actual_ocr_required", 4)
        gen, generation = read_run(manifest["workspace"], alignment["metadata"]["generation_run"])
        config = read_json(gen / "plan.json")["config"]
        recipe_id = config.get("recipe_id", "ar_core")
        here = Path(__file__).parent
        generator = here / ("generate_diverse.py" if recipe_id == "ar_diverse_v1" else "generate.py")
        recipe = here.parent / "recipes" / ("ar_diverse_v1.json" if recipe_id == "ar_diverse_v1" else "ar_core.json")
        expected = {"generator_sha256": hashlib.sha256(generator.read_bytes()).hexdigest(),
                    "renderer_sha256": hashlib.sha256((here / "render.py").read_bytes()).hexdigest(),
                    "recipe_sha256": hashlib.sha256(recipe.read_bytes()).hexdigest()}
        if recipe_id not in {"ar_core", "ar_diverse_v1"} or any(config.get(k) != v for k, v in expected.items()):
            raise LabError("generation_recipe_changed", 4)
        rows = read_json(source / "alignment.json")
        included, _ = checked_examples(rows)
        exclusions.update(r["reason"] for r in rows if not r["included"])
        for example in included:
            if example.example_id in origins:
                raise LabError("duplicate_example", 4)
            examples.append(example)
            origins[example.example_id] = {"source_export_sha256": export_sha, "recipe_id": recipe_id}
        recipes[recipe_id] += len(included)
        sources.append({"manifest_sha256": export_sha, "evidence_chain_sha256": content_hash(manifest["source_bindings"]),
                        "generation_sha256": content_hash(generation), "recipe_id": recipe_id, "code": expected,
                        "counts": manifest["counts"], "source_kind": "synthetic"})
    counts = check_partitions([{"split": e.split, "group_id": e.group_id, "template_family": e.template_family,
                                "image_sha256": e.lineage["image_sha256"]} for e in examples])
    if len({e.lineage["image_sha256"] for e in examples}) != len(examples):
        raise LabError("duplicate_image", 4)
    schema = LiteralReceipt.model_json_schema()
    memberships, payloads = {}, {}
    for split in ("train", "dev", "test"):
        selected = sorted((e for e in examples if e.split == split), key=lambda e: e.example_id)
        memberships[split], chunks = [], []
        for index, example in enumerate(selected):
            row = (json.dumps(messages(example, schema), sort_keys=True, ensure_ascii=True) + "\n").encode()
            chunks.append(row)
            memberships[split].append({"example_id": example.example_id, "group_id": example.group_id,
                "template_family": example.template_family, "image_sha256": example.lineage["image_sha256"],
                "source_kind": "synthetic", "split": split, "row_index": index,
                "row_sha256": hashlib.sha256(row).hexdigest(), "evidence": [e.model_dump() for e in example.evidence],
                **origins[example.example_id]})
        payloads[split + ".jsonl"] = b"".join(chunks)
    payloads.update({"schema.json": encoded(schema), "prompt.txt": INSTRUCTION.encode(),
        "membership.json": encoded(memberships), "coverage.json": encoded({"counts": counts,
            "items": sum(len(e.target.items) for e in examples), "exclusions": dict(exclusions),
            "recipes": dict(recipes), "synthetic_only": True, "real_world_quality_claim": False}),
        "contract.py": (CLOUD / "contract.py").read_bytes(), "validate_data.py": (CLOUD / "validate_data.py").read_bytes()})
    if any(len(b) > 8 * 1024**2 for b in payloads.values()):
        raise LabError("cloud_data_file_budget", 5)
    manifest = {"schema_version": "receipt-cloud-data.v1", "simulation_only": True, "training_run": False,
        "counts": counts, "model": MODEL, "source_exports": sources,
        "files": {name: {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for name, b in payloads.items()}}
    output.mkdir()
    atomic_new(output / ".incomplete", b"receipt-cloud-data-attempt.v1\n")
    for name, b in payloads.items():
        atomic_new(output / name, b)
    atomic_new(output / "manifest.json", encoded(manifest))
    validate_data(output, building=True)
    (output / ".incomplete").unlink()
    return {"status": "cloud_data_created", "counts": counts, "examples": len(examples),
            "simulation_only": True, "training_run": False, "manifest_sha256": hashlib.sha256((output / "manifest.json").read_bytes()).hexdigest()}


def create_package(data, output):
    from cloud.validate_data import validate_data, FILES
    data, output = checked_path(data), checked_path(output)
    if output.is_relative_to(data):
        raise LabError("output_overlaps_input", 3)
    if output.exists():
        raise LabError("destination_exists", 3)
    manifest, _ = validate_data(data)
    payloads = {"data/" + name: (data / name).read_bytes() for name in FILES | {"manifest.json"}}
    payloads.update({name: (CLOUD / name).read_bytes() for name in TRAINING_FILES})
    inventory = {name: {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for name, b in payloads.items()}
    package = {"schema_version": "receipt-cloud-package.v1", "counts": manifest["counts"], "simulation_only": True,
               "data_manifest_sha256": hashlib.sha256((data / "manifest.json").read_bytes()).hexdigest(),
               "gpu_run": "not_run", "training_run": False, "files": inventory}
    output.mkdir()
    atomic_new(output / ".incomplete", b"receipt-cloud-package-attempt.v1\n")
    (output / "data").mkdir()
    for name, b in payloads.items():
        atomic_new(output / name, b)
    atomic_new(output / "package-manifest.json", encoded(package))
    validate_data(output / "data")
    for name, spec in inventory.items():
        if (output / name).stat().st_size != spec["bytes"] or hashlib.sha256((output / name).read_bytes()).hexdigest() != spec["sha256"]:
            raise LabError("package_integrity", 4)
    (output / ".incomplete").unlink()
    return {"status": "cloud_package_created", "counts": manifest["counts"], "files": len(inventory),
            "gpu_run": "not_run", "package_manifest_sha256": hashlib.sha256((output / "package-manifest.json").read_bytes()).hexdigest()}
