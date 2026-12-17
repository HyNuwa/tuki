"""Evaluation harness for Tier 0 spatial parsing on warm PaddleOCR (PP-OCRv6_small) runs."""

from collections import Counter
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import statistics
import sys
import time

from receipt_lab.spatial_parser import parse_spatial_receipt
from receipt_lab.workspace import LabError, atomic_new, checked_path, encoded


_PARENTS = Path(__file__).resolve().parents
REPO = _PARENTS[3] if len(_PARENTS) > 3 else _PARENTS[-1]
OCR_WORKER_DIR = REPO / "spikes/s3-extraction/ocr-worker"


def _norm_desc(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9\s]", " ", (text or "").upper())).strip()


def _desc_matches(got: str, exp: str) -> bool:
    ng, ne = _norm_desc(got), _norm_desc(exp)
    if not ng or not ne:
        return False
    if ng == ne or ne.startswith(ng) or ng.startswith(ne[:18]):
        return True
    return SequenceMatcher(None, ng, ne).ratio() >= 0.85


def score_prediction(prediction, sample, *, parser_ms=0.0, ocr_s=0.0):
    """Score one spatial_parser prediction against ar_unlabeled_v1 ground truth."""
    tx = sample["transaction"]
    expect_accept = bool(sample["expect_accept"])
    status = prediction.get("status")
    accepted = status == "accepted"

    if tx["document_kind"] == "payment_only":
        false_accept_money = accepted
        if status == "rejected_non_purchase" and not prediction.get("items"):
            category = "correct_reject_non_purchase"
        elif accepted:
            category = "false_accept_monetary"
        else:
            category = "correct_abstain"
        return {
            "sample_id": sample["sample_id"],
            "family": sample["family"],
            "variant": sample["variant"],
            "split": sample["split"],
            "expect_accept": False,
            "status": status,
            "accepted": accepted,
            "false_accepted_monetary_error": false_accept_money,
            "exact_items_amounts": not prediction.get("items"),
            "exact_items_full": not prediction.get("items"),
            "item_precision": 1.0 if not prediction.get("items") else 0.0,
            "item_recall": 1.0,
            "item_f1": 1.0 if not prediction.get("items") else 0.0,
            "discount_deduct_exact": True,
            "total_exact": True,
            "outcome_category": category,
            "reasons": list(prediction.get("reasons", [])),
            "parser_ms": round(float(parser_ms), 4),
            "ocr_s": round(float(ocr_s), 4),
        }

    exp_items = tx["items"]
    got_items = prediction.get("items", [])

    exp_amts = [i["line_amount_atomic"] for i in exp_items]
    got_amts = [i.get("lineTotalAtomic") for i in got_items]
    exact_items_amounts = got_amts == exp_amts

    exp_deducts = sorted(
        int(d["amount_atomic"]) for d in tx["discounts"] if d["accounting"] == "deduct_from_items"
    )
    got_deducts = sorted(
        int(d["amountAtomic"]) for d in prediction.get("discounts", []) if d.get("accounting") == "deduct_from_items"
    )
    discount_deduct_exact = got_deducts == exp_deducts

    total_exact = (
        prediction.get("totalAtomic") is None
        if sample.get("missing_total")
        else prediction.get("totalAtomic") == tx["total_atomic"]
    )

    # One-to-one item pair matching (exact atomic amount + normalized description match).
    used_exp = set()
    matched_pairs = 0
    for g in got_items:
        for idx, e in enumerate(exp_items):
            if idx in used_exp:
                continue
            if g.get("lineTotalAtomic") == e["line_amount_atomic"] and _desc_matches(
                g.get("description", ""), e["description"]
            ):
                used_exp.add(idx)
                matched_pairs += 1
                break

    precision = matched_pairs / len(got_items) if got_items else (1.0 if not exp_items else 0.0)
    recall = matched_pairs / len(exp_items) if exp_items else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    exact_items_full = exact_items_amounts and len(got_items) == len(exp_items)
    if exact_items_full:
        for g, e in zip(got_items, exp_items):
            if not _desc_matches(g.get("description", ""), e["description"]):
                exact_items_full = False
                break
            if e.get("print_qty_unit"):
                if g.get("quantity") != e["quantity_canonical"] or g.get("unitPriceAtomic") != e["unit_price_atomic"]:
                    exact_items_full = False
                    break

    monetary_exact = exact_items_amounts and discount_deduct_exact and total_exact
    false_accept_money = accepted and (not expect_accept or not monetary_exact)

    if not expect_accept:
        category = "false_accept_monetary" if accepted else "correct_abstain"
    elif accepted:
        if not monetary_exact:
            category = "false_accept_monetary"
        elif exact_items_full:
            category = "correct_accept"
        else:
            category = "false_accept_desc"
    else:
        category = "abstained_valid_purchase"

    return {
        "sample_id": sample["sample_id"],
        "family": sample["family"],
        "variant": sample["variant"],
        "split": sample["split"],
        "expect_accept": expect_accept,
        "status": status,
        "accepted": accepted,
        "false_accepted_monetary_error": false_accept_money,
        "exact_items_amounts": exact_items_amounts,
        "exact_items_full": exact_items_full,
        "item_precision": round(precision, 4),
        "item_recall": round(recall, 4),
        "item_f1": round(f1, 4),
        "discount_deduct_exact": discount_deduct_exact,
        "total_exact": total_exact,
        "outcome_category": category,
        "reasons": list(prediction.get("reasons", [])),
        "parser_ms": round(float(parser_ms), 4),
        "ocr_s": round(float(ocr_s), 4),
    }


def _slice_stats(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0}
    exp_acc = [r for r in rows if r["expect_accept"]]
    acc = [r for r in rows if r["accepted"]]
    false_money = [r for r in rows if r["false_accepted_monetary_error"]]
    valid_acc = [r for r in exp_acc if r["accepted"]]
    return {
        "n": n,
        "expected_accept": len(exp_acc),
        "accepted_count": len(acc),
        "accepted_coverage_pct": round(100.0 * len(valid_acc) / len(exp_acc), 2) if exp_acc else 0.0,
        "false_accepted_monetary_errors": len(false_money),
        "false_accepted_monetary_rate_pct": round(100.0 * len(false_money) / len(acc), 2) if acc else 0.0,
        "exact_items_amounts_count": sum(1 for r in exp_acc if r["exact_items_amounts"]),
        "exact_items_full_count": sum(1 for r in exp_acc if r["exact_items_full"]),
        "mean_item_f1": round(statistics.mean(r["item_f1"] for r in exp_acc), 4) if exp_acc else 0.0,
        "outcomes": dict(Counter(r["outcome_category"] for r in rows)),
    }


def aggregate_scores(rows, *, peak_rss_bytes=None):
    """Aggregate per-sample evaluation metrics overall, by family, and by variant."""
    overall = _slice_stats(rows)
    parser_times = [r["parser_ms"] for r in rows]
    ocr_times = [r["ocr_s"] for r in rows if r["ocr_s"] > 0]
    reason_counts = Counter(reason for r in rows for reason in r["reasons"])

    by_family = {}
    for fam in sorted({r["family"] for r in rows}):
        by_family[fam] = _slice_stats([r for r in rows if r["family"] == fam])

    by_variant = {}
    for var in sorted({r["variant"] for r in rows}):
        by_variant[var] = _slice_stats([r for r in rows if r["variant"] == var])

    return {
        "schema_version": "spatial-eval-summary.v1",
        "total_samples": overall["n"],
        "expected_accept": overall.get("expected_accept", 0),
        "accepted_count": overall.get("accepted_count", 0),
        "accepted_coverage_pct": overall.get("accepted_coverage_pct", 0.0),
        "false_accepted_monetary_errors": overall.get("false_accepted_monetary_errors", 0),
        "false_accepted_monetary_rate_pct": overall.get("false_accepted_monetary_rate_pct", 0.0),
        "exact_items_amounts_count": overall.get("exact_items_amounts_count", 0),
        "exact_items_full_count": overall.get("exact_items_full_count", 0),
        "mean_item_f1": overall.get("mean_item_f1", 0.0),
        "outcomes": overall.get("outcomes", {}),
        "abstention_reason_counts": dict(reason_counts),
        "parser_ms_p50": round(statistics.median(parser_times), 4) if parser_times else 0.0,
        "parser_ms_max": round(max(parser_times), 4) if parser_times else 0.0,
        "ocr_s_p50": round(statistics.median(ocr_times), 4) if ocr_times else 0.0,
        "ocr_s_max": round(max(ocr_times), 4) if ocr_times else 0.0,
        "peak_rss_bytes": peak_rss_bytes,
        "by_family": by_family,
        "by_variant": by_variant,
    }


def _make_warm_paddle_runner(models_dir, cache_dir, *, max_pixels=4_000_000):
    """Initialize ONE resident PP-OCRv6_small engine reusing existing ocr-worker code unchanged."""
    if str(OCR_WORKER_DIR) not in sys.path:
        sys.path.insert(0, str(OCR_WORKER_DIR))
    from PIL import Image
    import pipeline_worker
    import worker

    cache = checked_path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    models = worker.verify_models(str(models_dir))

    with worker.quiet_runtime(), worker.python_network_offline(), worker.runtime_environment(cache):
        engine = worker.paddle_engine(models)

    def run_one(image_path: Path):
        with Image.open(image_path) as img:
            img.load()
            rgb = img.convert("RGB")
            if rgb.width * rgb.height > max_pixels:
                scale = (max_pixels / (rgb.width * rgb.height)) ** 0.5
                rgb = rgb.resize((max(2, int(rgb.width * scale)), max(2, int(rgb.height * scale))), Image.Resampling.LANCZOS)
            width, height = rgb.size
        with worker.quiet_runtime(), worker.python_network_offline(), worker.runtime_environment(cache):
            results = iter(engine(rgb))
            raw = next(results)
            if next(results, None) is not None:
                raise LabError("invalid_ocr_result", 4)
            return worker.regions_from(raw, width, height)

    return run_one, pipeline_worker.peak_rss


def current_rss_bytes():
    """Return current process working-set RSS in bytes (Windows & POSIX)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (key, ctypes.c_size_t)
                for key in ("peak", "working", "pagedPeak", "paged", "nonpagedPeak", "nonpaged", "pagefile", "pagefilePeak")
            ]

        value = Counters()
        value.cb = ctypes.sizeof(value)
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        measure = ctypes.windll.psapi.GetProcessMemoryInfo
        measure.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        measure.restype = wintypes.BOOL
        if not measure(current(), ctypes.byref(value), value.cb):
            return None
        return int(value.working)
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) * 1024
        except OSError:
            pass
    import resource

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == "darwin" else value * 1024)


def peak_rss_bytes():
    """Return process peak working-set RSS in bytes (Windows & POSIX)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (key, ctypes.c_size_t)
                for key in ("peak", "working", "pagedPeak", "paged", "nonpagedPeak", "nonpaged", "pagefile", "pagefilePeak")
            ]

        value = Counters()
        value.cb = ctypes.sizeof(value)
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        measure = ctypes.windll.psapi.GetProcessMemoryInfo
        measure.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        measure.restype = wintypes.BOOL
        if not measure(current(), ctypes.byref(value), value.cb):
            return None
        return int(value.peak)
    import resource

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == "darwin" else value * 1024)


def rapidocr_regions_from(output):
    """Normalize RapidOCROutput into Tuki's raw regions[{text, score, polygon}] contract."""
    boxes = getattr(output, "boxes", None)
    txts = getattr(output, "txts", None)
    scores = getattr(output, "scores", None)
    if boxes is None or txts is None or scores is None:
        return []
    regions = []
    for box, text, score in zip(boxes, txts, scores):
        pts = box.tolist() if hasattr(box, "tolist") else box
        if not isinstance(text, str) or not text.strip() or len(pts) != 4:
            continue
        regions.append(
            {
                "text": text,
                "score": float(score),
                "polygon": [[float(p[0]), float(p[1])] for p in pts],
            }
        )
    return regions


def make_rapidocr_runner(
    model_root_dir,
    *,
    model_type="small",
    lang_type="es",
    intra_threads=2,
    max_pixels=4_000_000,
    max_side_len=4000,
    enable_cpu_mem_arena=False,
):
    """Initialize ONE resident RapidOCR >= 3.10 PP-OCRv6 ONNX CPU engine."""
    import numpy as np
    from PIL import Image
    from rapidocr import EngineType, ModelType, OCRVersion, RapidOCR

    model_root = checked_path(model_root_dir)
    model_root.mkdir(parents=True, exist_ok=True)
    m_type = ModelType[model_type.upper()]
    params = {
        "Global.use_cls": False,
        "Global.max_side_len": int(max_side_len),
        "Global.model_root_dir": str(model_root),
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": int(intra_threads),
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.onnxruntime.enable_cpu_mem_arena": bool(enable_cpu_mem_arena),
        "Det.engine_type": EngineType.ONNXRUNTIME,
        "Det.ocr_version": OCRVersion.PPOCRV6,
        "Det.model_type": m_type,
        "Rec.engine_type": EngineType.ONNXRUNTIME,
        "Rec.ocr_version": OCRVersion.PPOCRV6,
        "Rec.model_type": m_type,
        "Rec.lang_type": lang_type,
    }
    engine = RapidOCR(params=params)

    def run_one(image_path: Path):
        with Image.open(image_path) as img:
            img.load()
            rgb = img.convert("RGB")
            if rgb.width * rgb.height > max_pixels:
                scale = (max_pixels / (rgb.width * rgb.height)) ** 0.5
                rgb = rgb.resize((max(2, int(rgb.width * scale)), max(2, int(rgb.height * scale))), Image.Resampling.LANCZOS)
            bgr = np.asarray(rgb)[:, :, ::-1].copy()
        out = engine(bgr)
        return rapidocr_regions_from(out)

    return run_one, peak_rss_bytes


def run_ocr_soak(image_paths, *, ocr_runner, rss_fn=None, iterations=100):
    """Run warm sequential soak over image_paths, recording latency percentiles and RSS drift."""
    paths = list(image_paths)
    if not paths or iterations < 1:
        raise LabError("invalid_soak_arguments", 2)
    rss_reader = rss_fn or current_rss_bytes

    rss_before = rss_reader()
    # One warm-up call to separate cold session allocation from steady-state drift.
    ocr_runner(paths[0])
    rss_after_warmup = rss_reader()

    latencies = []
    rss_samples = []
    for idx in range(iterations):
        p = paths[idx % len(paths)]
        t0 = time.perf_counter()
        ocr_runner(p)
        latencies.append(time.perf_counter() - t0)
        rss_val = rss_reader()
        if rss_val is not None:
            rss_samples.append(rss_val)

    lat_sorted = sorted(latencies)
    p95_idx = min(len(lat_sorted) - 1, int(len(lat_sorted) * 0.95))
    rss_final = rss_samples[-1] if rss_samples else rss_reader()
    rss_delta = (rss_final - rss_after_warmup) if (rss_final is not None and rss_after_warmup is not None) else None
    return {
        "iterations": iterations,
        "ocr_s_p50": round(statistics.median(lat_sorted), 4),
        "ocr_s_p95": round(lat_sorted[p95_idx], 4),
        "ocr_s_max": round(lat_sorted[-1], 4),
        "rss_before_bytes": rss_before,
        "rss_after_warmup_bytes": rss_after_warmup,
        "rss_final_bytes": rss_final,
        "rss_max_sampled_bytes": max(rss_samples) if rss_samples else rss_final,
        "rss_delta_bytes": rss_delta,
    }


def run_warm_paddle_eval(
    run_dir,
    *,
    output_dir,
    models_dir=None,
    cache_dir=None,
    limit=None,
    max_pixels=4_000_000,
    ocr_runner=None,
    rss_fn=None,
):
    """Run warm OCR (PaddleOCR default or injected runner) + Tier 0 spatial parser outside Git."""
    run_path = checked_path(run_dir)
    out_path = checked_path(output_dir)
    if out_path.exists():
        raise LabError("destination_exists", 3)

    plan_file = run_path / "plan.json"
    if not plan_file.is_file():
        raise LabError("missing_plan", 4)
    plan_doc = json.loads(plan_file.read_bytes())
    samples = plan_doc["samples"]
    if limit is not None:
        samples = samples[:limit]

    if ocr_runner is None:
        if models_dir is None or cache_dir is None:
            raise LabError("missing_ocr_runtime_paths", 2)
        ocr_runner, rss_fn = _make_warm_paddle_runner(models_dir, cache_dir, max_pixels=max_pixels)

    rows = []
    details = []
    for sample in samples:
        img_path = run_path / "images" / f"{sample['sample_id']}.png"
        if not img_path.is_file():
            raise LabError("missing_sample_image", 4)

        t0 = time.perf_counter()
        regions = ocr_runner(img_path)
        ocr_s = time.perf_counter() - t0

        t1 = time.perf_counter()
        pred = parse_spatial_receipt(regions)
        parser_ms = (time.perf_counter() - t1) * 1000.0

        scored = score_prediction(pred, sample, parser_ms=parser_ms, ocr_s=ocr_s)
        rows.append(scored)
        details.append(
            {
                "score": scored,
                "prediction": pred,
                "region_count": len(regions),
            }
        )

    peak_rss_bytes = rss_fn() if rss_fn is not None else None
    summary = aggregate_scores(rows, peak_rss_bytes=peak_rss_bytes)

    out_path.mkdir(parents=True)
    atomic_new(out_path / "summary.json", encoded(summary))
    atomic_new(out_path / "details.json", encoded(details))
    return summary
