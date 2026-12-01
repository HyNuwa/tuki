"""Safe aggregate stage reports; never print OCR or receipt values."""
from collections import Counter

from receipt_lab.workspace import read_run, read_json, LabError


def report_run(workspace, run_id):
    directory, manifest = read_run(workspace, run_id)
    if "report.json" in manifest["files"]:
        return read_json(directory / "report.json")
    if "plan.json" in manifest["files"]:
        samples = read_json(directory / "plan.json")["samples"]
        return {"status":"generated_only","images":len(samples),"groups":len({s["group_id"] for s in samples}),
            "families":dict(Counter(s["family"] for s in samples)), "assigned_images":dict(Counter(s["split"] for s in samples)),
            "ocr_confirmed_by_this_run":False,"training_examples_confirmed_by_this_run":0}
    raise LabError("report_unavailable",3)
