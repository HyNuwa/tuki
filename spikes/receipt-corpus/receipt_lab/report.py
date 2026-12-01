"""Safe aggregate stage reports; never print OCR or receipt values."""
from collections import Counter
import math

from receipt_lab.workspace import read_run, read_json, LabError


def aggregate_only(value, key=""):
    literals = {"status":{"ocr_complete","processed_with_failures","resource_blocked"},
                "error":{"ocr_memory_budget","ocr_output_budget","ocr_wall_budget"},"policy":{"prevariant-v1"}}
    omitted = {"run_id","failed_sample_id"}
    keys = set(("requested successful failed executed reused elapsed_seconds median_executed_seconds max_sampled_child_rss_bytes "
                "observations included reasons counts train dev test real_receipt_quality_claim completed observation "
                "max_sampled_child_rss_bytes min_sampled_host_available_bytes seconds empty_positive_created "
                "geometry_checked payment_only multi_region_field unreadable_product ambiguous_geometry merged_rows "
                "mixed_product_region unverified_product_text cross_role_region overlapping_roles ambiguous_numeric_tokens "
                "numeric_ocr_mismatch invalid_numeric_literal unreviewed_export_span normalization_failed upstream_failed").split())
    if key in literals:
        if type(value) is str and value in literals[key]:
            return value
    elif isinstance(value,dict):
        if not set(value) - keys - literals.keys() - omitted:
            return {name:aggregate_only(entry,name) for name,entry in value.items() if name not in omitted}
    elif value is None or type(value) in (int,bool):
        if value is None or value >= 0:
            return value
    elif type(value) is float and math.isfinite(value) and value >= 0:
        return value
    raise LabError("invalid_aggregate_report",4)


def report_run(workspace, run_id):
    directory, manifest = read_run(workspace, run_id)
    if "report.json" in manifest["files"]:
        if manifest["metadata"].get("stage") not in {"ocr","align","split","ocr_attempt"}:
            raise LabError("invalid_aggregate_report",4)
        report = read_json(directory / "report.json")
        if not isinstance(report,dict):
            raise LabError("invalid_aggregate_report",4)
        return aggregate_only(report)
    if "plan.json" in manifest["files"]:
        samples = read_json(directory / "plan.json")["samples"]
        families = {"columns","compact","degraded","footer-noise","multiline","promotions","qty-first","weighted"}
        if any(s["family"] not in families or s["split"] not in {"train","dev","test"} for s in samples):
            raise LabError("invalid_aggregate_report",4)
        return {"status":"generated_only","images":len(samples),"groups":len({s["group_id"] for s in samples}),
            "families":dict(Counter(s["family"] for s in samples)), "assigned_images":dict(Counter(s["split"] for s in samples)),
            "ocr_confirmed_by_this_run":False,"training_examples_confirmed_by_this_run":0}
    raise LabError("report_unavailable",3)
