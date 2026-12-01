"""Validate pre-variant assignments without ever rerandomizing observations."""
from collections import Counter

from receipt_lab.workspace import LabError, encoded, read_run, read_json, publish_run
from receipt_lab.records import content_hash


def check_partitions(rows):
    owners = {"group_id":{}, "template_family":{}, "image_sha256":{}}
    for row in rows:
        split = row["split"]
        if split not in ("train", "dev", "test"):
            raise LabError("unassigned_split", 4)
        for key, values in owners.items():
            value = row.get(key)
            if value is not None and values.setdefault(value, split) != split:
                raise LabError("cross_partition_connection", 4)
    return dict(Counter(r["split"] for r in rows))


def freeze_split(workspace, generation_run):
    directory, manifest = read_run(workspace, generation_run)
    plan = read_json(directory / "plan.json")["samples"]
    rows = [{"sample_id":s["sample_id"],"group_id":s["group_id"],"template_family":s["family"],
             "split":s["split"],"image_sha256":manifest["files"][f"images/{s['sample_id']}.png"]["sha256"]} for s in plan]
    counts = check_partitions(rows)
    run_id = "split-" + content_hash({"generation":manifest,"policy":"prevariant-v1"})[:24]
    publish_run(workspace, run_id, {"assignments.json":encoded(rows),"report.json":encoded({"counts":counts,"policy":"prevariant-v1"})},
                {"stage":"split","generation_run":generation_run})
    return {"status":"frozen","run_id":run_id,"counts":counts}
