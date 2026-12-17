"""Aggregate-only Linux container benchmark for offline RapidOCR ONNX + Tier 0 spatial parser.

Runs strictly offline (verified SHA-256 ONNX weights mounted read-only, Python sockets blocked
during init and inference) inside a resource-bounded Linux container (e.g., --cpus=2 --memory=4g
--network=none) and emits aggregate latency, acceptance, and Linux cgroup/proc memory telemetry
without printing any receipt text, filenames, or personal identifiers.
"""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import tempfile
import time

from receipt_lab.rapidocr_adapter import ALLOWED_EXTENSIONS, RapidOCREngine
from receipt_lab.spatial_parser import parse_spatial_receipt
from receipt_lab.unlabeled_gen import build_long_receipt_sample, render_unlabeled


def _read_text_or_none(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _proc_status_bytes(key: str) -> int | None:
    text = _read_text_or_none("/proc/self/status")
    if not text:
        return None
    prefix = f"{key}:"
    for line in text.splitlines():
        if line.startswith(prefix):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                # /proc/self/status reports kB (KiB).
                return int(parts[1]) * 1024
    return None


def _cgroup_memory_stats() -> dict:
    def _int_or_str(path: str):
        val = _read_text_or_none(path)
        if val is None:
            return None
        return int(val) if val.isdigit() else val

    return {
        "memoryMaxBytes": _int_or_str("/sys/fs/cgroup/memory.max"),
        "memoryCurrentBytes": _int_or_str("/sys/fs/cgroup/memory.current"),
        "memoryPeakBytes": _int_or_str("/sys/fs/cgroup/memory.peak"),
        "cpuMax": _read_text_or_none("/sys/fs/cgroup/cpu.max"),
    }


def _to_mib(value: int | None) -> float | None:
    if value is None or not isinstance(value, int):
        return None
    return round(value / (1024 * 1024), 2)


def _snapshot_mem() -> dict:
    vm_rss = _proc_status_bytes("VmRSS")
    vm_hwm = _proc_status_bytes("VmHWM")
    cg = _cgroup_memory_stats()
    return {
        "procVmRssMiB": _to_mib(vm_rss),
        "procVmHwmMiB": _to_mib(vm_hwm),
        "cgroupCurrentMiB": _to_mib(cg["memoryCurrentBytes"]),
        "cgroupPeakMiB": _to_mib(cg["memoryPeakBytes"]),
        "cgroupMaxMiB": _to_mib(cg["memoryMaxBytes"]),
        "cgroupCpuMax": cg["cpuMax"],
    }


def main():
    parser = argparse.ArgumentParser(description="Offline Linux RapidOCR + Tier 0 container benchmark")
    parser.add_argument("--models-dir", required=True, help="Read-only directory with pinned ONNX models")
    parser.add_argument("--tickets-dir", default=None, help="Optional read-only directory with real receipt images")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--max-pixels", type=int, default=4_000_000)
    parser.add_argument("--soak-iterations", type=int, default=50)
    parser.add_argument(
        "--font",
        default="/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        help="Monospace font path for synthetic 40-item receipt render",
    )
    parser.add_argument("--output-json", default=None, help="Optional path to write aggregate summary JSON")
    args = parser.parse_args()

    t_init0 = time.perf_counter()
    engine = RapidOCREngine(
        args.models_dir,
        intra_threads=args.threads,
        max_pixels=args.max_pixels,
        enable_cpu_mem_arena=False,
        auto_rotate=True,
    )
    init_s = round(time.perf_counter() - t_init0, 3)
    mem_after_init = _snapshot_mem()

    # 1. Synthetic 40-item tall receipt stress check (in container /tmp).
    long_sample = build_long_receipt_sample(item_count=40, seed=42)
    with tempfile.TemporaryDirectory(prefix="tuki-linux-long-") as scratch:
        long_path = Path(scratch) / "long40.png"
        png_bytes, _meta = render_unlabeled(long_sample, args.font)
        long_path.write_bytes(png_bytes)

        long_res = engine.extract_and_parse(long_path)
        long_pred = long_res["prediction"]
        long_exp_amts = [it["line_amount_atomic"] for it in long_sample["transaction"]["items"]]
        long_got_amts = [it["lineTotalAtomic"] for it in long_pred["items"]]
        long_summary = {
            "status": long_pred["status"],
            "itemCount": len(long_pred["items"]),
            "exactAmountsMatch": long_got_amts == long_exp_amts,
            "totalExact": long_pred["totalAtomic"] == long_sample["transaction"]["total_atomic"],
            "regionCount": long_res["ocr"]["regionCount"],
            "ocrSeconds": long_res["ocr"]["elapsedSeconds"],
            "parserMs": long_res["parserMs"],
            "memoryAfter": _snapshot_mem(),
        }

        # 2. Optional read-only real-receipt directory pass (aggregate metrics only).
        real_summary = None
        real_paths = []
        if args.tickets_dir:
            tdir = Path(args.tickets_dir)
            real_paths = sorted(
                p for p in tdir.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_EXTENSIONS
            )
            ocr_all, ocr_upright, parser_all = [], [], []
            accepted_n = 0
            needs_review_n = 0
            rejected_n = 0
            rotated_n = 0
            accepted_items_total = 0
            reason_counts = Counter()
            per_item_digest = []

            t_real0 = time.perf_counter()
            for idx, img_path in enumerate(real_paths, 1):
                sha10 = hashlib.sha256(img_path.read_bytes()).hexdigest()[:10]
                out = engine.extract_and_parse(img_path)
                pred = out["prediction"]
                ocr_s = out["ocr"]["elapsedSeconds"]
                p_ms = out["parserMs"]
                rot = out["ocr"]["rotationAppliedDeg"]

                ocr_all.append(ocr_s)
                if rot == 0:
                    ocr_upright.append(ocr_s)
                else:
                    rotated_n += 1
                parser_all.append(p_ms)

                if pred["status"] == "accepted":
                    accepted_n += 1
                    accepted_items_total += len(pred["items"])
                elif pred["status"] == "rejected_non_purchase":
                    rejected_n += 1
                else:
                    needs_review_n += 1
                for r in pred["reasons"]:
                    reason_counts[r] += 1

                per_item_digest.append(
                    {
                        "idx": idx,
                        "sha10": sha10,
                        "rot": rot,
                        "status": pred["status"],
                        "items": len(pred["items"]),
                        "total": pred["totalAtomic"],
                        "ocr_s": ocr_s,
                        "parser_ms": p_ms,
                    }
                )

            real_wall_s = round(time.perf_counter() - t_real0, 2)
            ocr_sorted = sorted(ocr_all)
            up_sorted = sorted(ocr_upright)
            p_sorted = sorted(parser_all)
            real_summary = {
                "count": len(real_paths),
                "wallSeconds": real_wall_s,
                "acceptedCount": accepted_n,
                "acceptedItemsTotal": accepted_items_total,
                "needsReviewCount": needs_review_n,
                "rejectedCount": rejected_n,
                "rotatedCount": rotated_n,
                "ocrP50Seconds": round(statistics.median(ocr_sorted), 3) if ocr_sorted else 0.0,
                "ocrP95Seconds": round(ocr_sorted[min(len(ocr_sorted) - 1, int(len(ocr_sorted) * 0.95))], 3) if ocr_sorted else 0.0,
                "ocrMaxSeconds": round(max(ocr_sorted), 3) if ocr_sorted else 0.0,
                "uprightOcrP50Seconds": round(statistics.median(up_sorted), 3) if up_sorted else 0.0,
                "uprightOcrMaxSeconds": round(max(up_sorted), 3) if up_sorted else 0.0,
                "parserP50Ms": round(statistics.median(p_sorted), 2) if p_sorted else 0.0,
                "parserMaxMs": round(max(p_sorted), 2) if p_sorted else 0.0,
                "reasonCounts": dict(reason_counts),
                "memoryAfter": _snapshot_mem(),
                "compactDigest": per_item_digest,
            }

        # 3. Bounded warm soak cycling upright real images (or long40) to prove zero memory leak under Linux glibc.
        soak_pool = [p for p in real_paths if p.stat().st_size <= 1_500_000] if real_paths else []
        if not soak_pool:
            soak_pool = [long_path]
        else:
            soak_pool.append(long_path)

        soak_summary = None
        if args.soak_iterations > 0:
            # Warmup iteration before recording soak baseline.
            engine.extract_and_parse(soak_pool[0])
            rss_start = _proc_status_bytes("VmRSS")
            cg_start = _cgroup_memory_stats()["memoryCurrentBytes"]
            soak_ocr = []
            t_soak0 = time.perf_counter()
            for i in range(args.soak_iterations):
                target = soak_pool[i % len(soak_pool)]
                out = engine.extract_and_parse(target)
                soak_ocr.append(out["ocr"]["elapsedSeconds"])
            soak_wall_s = round(time.perf_counter() - t_soak0, 2)
            rss_end = _proc_status_bytes("VmRSS")
            cg_end = _cgroup_memory_stats()["memoryCurrentBytes"]
            soak_sorted = sorted(soak_ocr)
            soak_summary = {
                "iterations": args.soak_iterations,
                "poolSize": len(soak_pool),
                "wallSeconds": soak_wall_s,
                "ocrP50Seconds": round(statistics.median(soak_sorted), 3),
                "ocrP95Seconds": round(soak_sorted[min(len(soak_sorted) - 1, int(len(soak_sorted) * 0.95))], 3),
                "ocrMaxSeconds": round(max(soak_sorted), 3),
                "rssStartMiB": _to_mib(rss_start),
                "rssEndMiB": _to_mib(rss_end),
                "rssDeltaMiB": round(((rss_end or 0) - (rss_start or 0)) / (1024 * 1024), 2),
                "cgroupStartMiB": _to_mib(cg_start),
                "cgroupEndMiB": _to_mib(cg_end),
                "memoryFinal": _snapshot_mem(),
            }

    report = {
        "schemaVersion": "linux-rapidocr-bench.v1",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpuCountVisible": os.cpu_count(),
        "intraThreads": args.threads,
        "maxPixels": args.max_pixels,
        "engineVersion": engine.engine_version,
        "modelVersion": engine.model_version,
        "initSeconds": init_s,
        "memoryAfterInit": mem_after_init,
        "long40": long_summary,
        "real21": real_summary,
        "soak": soak_summary,
        "memoryFinal": _snapshot_mem(),
    }

    payload = json.dumps(report, indent=2)
    if args.output_json:
        Path(args.output_json).write_text(payload, encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
