"""Offline receipt lab entry point. Error output never includes input values."""

import argparse
import json
import sys

from receipt_lab.workspace import LabError, initialize


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise LabError("invalid_arguments", 2)


def main(argv=None):
    try:
        parser = Parser(description="Isolated receipt corpus lab (offline foundation).",
                        allow_abbrev=False)
        commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
        init = commands.add_parser("init", help="Create a new outside-Git workspace.",
                                   allow_abbrev=False)
        init.add_argument("--workspace", required=True)
        sources = commands.add_parser("sources", help="Inspect source policy without acquisition.", allow_abbrev=False)
        actions = sources.add_subparsers(dest="action", required=True, parser_class=Parser)
        audit = actions.add_parser("audit", help="Read a JSON-subset YAML registry, offline.", allow_abbrev=False)
        audit.add_argument("--workspace", required=True)
        audit.add_argument("--registry", required=True)
        audit.add_argument("--network", action="store_true", help="Reserved acquisition gate; T1 reports exit 3.")
        inspect = actions.add_parser("inspect", help="Audit local annotation mappings; no training output or network.", allow_abbrev=False)
        inspect.add_argument("--workspace", required=True)
        inspect.add_argument("--source", required=True, choices=("cord-v2", "synthetic-receipts-ocr"))
        inspect.add_argument("--input", required=True, help="Local source-annotations.v1 JSON bundle, at most 1 MiB.")
        inspect.add_argument("--limit", type=int, default=100, help="Inspect 1-100 supplied records (default: 100).")
        generate = commands.add_parser("generate", help="Render a new private Argentine synthetic run.", allow_abbrev=False)
        generate.add_argument("--workspace", required=True)
        generate.add_argument("--recipe", choices=("ar_core",), required=True)
        generate.add_argument("--count", type=int, default=100, help="Even image count 20-100 (default: 100).")
        generate.add_argument("--seed", type=int, default=42)
        generate.add_argument("--font", required=True, help="Installed local font; recorded by hash, never copied.")
        diverse = commands.add_parser("generate-diverse", help="Render one additive ar_diverse_v1 batch; legacy recipe unchanged.", allow_abbrev=False)
        diverse.add_argument("--workspace", required=True)
        diverse.add_argument("--count", type=int, default=100, help="Even batch image count 20-100 (default: 100).")
        diverse.add_argument("--batch-index", type=int, required=True, help="Predeclared batch index 0-11; groups never cross batches.")
        diverse.add_argument("--seed", type=int, default=42)
        diverse.add_argument("--font", required=True, help="Installed local font, recorded but not redistributed.")
        cloud = commands.add_parser("cloud-data", help="Build a new portable synthetic-only dataset, without uploads or training.", allow_abbrev=False)
        cloud.add_argument("--exports", nargs="+", required=True, help="1-13 validated local synthetic OCR exports.")
        cloud.add_argument("--output", required=True, help="New outside-Git destination; no overwrite.")
        package = commands.add_parser("cloud-pack", help="Copy validated synthetic data and manual GPU scripts into a new local package; no upload.", allow_abbrev=False)
        package.add_argument("--data", required=True, help="Validated receipt-cloud-data.v1 directory.")
        package.add_argument("--output", required=True, help="New outside-Git destination; no overwrite.")
        ocr = commands.add_parser("ocr", help="Run pinned PP-OCRv6 sequentially; reuse validated observation chunks.", allow_abbrev=False)
        ocr.add_argument("--workspace", required=True)
        ocr.add_argument("--run", required=True, help="Generation run ID.")
        ocr.add_argument("--python", required=True, help="Existing pinned Python 3.12 OCR executable.")
        ocr.add_argument("--models-dir", required=True)
        ocr.add_argument("--cache-dir", required=True)
        ocr.add_argument("--limit", type=int, help="Family representatives first; default: every image.")
        ocr.add_argument("--timeout", type=int, default=180, help="Per-image ceiling 1-180 seconds.")
        ocr.add_argument("--budget-seconds", type=int, default=14400, help="Declared run ceiling, at most four hours.")
        ocr.add_argument("--progress", action="store_true", help="Safe progress counts on stderr; no receipt text.")
        for name, help_text in (("align","Align a completed OCR run conservatively; no label repair."),
                                ("split","Freeze a generation run's existing group/family assignments."),
                                ("report","Read aggregate run counts; never print receipt text.")):
            command = commands.add_parser(name, help=help_text, allow_abbrev=False)
            command.add_argument("--workspace", required=True)
            command.add_argument("--run", required=True)
        export = commands.add_parser("export", help="Write a new private JSONL bundle from alignment evidence.", allow_abbrev=False)
        export.add_argument("--workspace", required=True)
        export.add_argument("--run", required=True)
        export.add_argument("--output", required=True)
        validate = commands.add_parser("validate", help="Check a private export and its source hashes read-only.", allow_abbrev=False)
        validate.add_argument("--output", required=True)
        args = parser.parse_args(argv)
        if args.command == "init":
            result = initialize(args.workspace)
        elif args.command == "generate":
            from receipt_lab.generate import generate as generate_run
            result = generate_run(args.workspace, args.count, args.seed, args.font)
        elif args.command == "generate-diverse":
            from receipt_lab.generate_diverse import generate as generate_diverse
            result = generate_diverse(args.workspace, args.count, args.seed, args.batch_index, args.font)
        elif args.command == "cloud-data":
            from receipt_lab.cloud_bundle import create_data
            result = create_data(args.exports, args.output)
        elif args.command == "cloud-pack":
            from receipt_lab.cloud_bundle import create_package
            result = create_package(args.data, args.output)
        elif args.command == "ocr":
            from receipt_lab.ocr import run_ocr
            result = run_ocr(args.workspace, args.run, args.python, args.models_dir, args.cache_dir,
                             limit=args.limit, timeout=args.timeout, budget=args.budget_seconds, progress=args.progress)
        elif args.command == "align":
            from receipt_lab.align import align_run
            result = align_run(args.workspace, args.run)
        elif args.command == "split":
            from receipt_lab.splits import freeze_split
            result = freeze_split(args.workspace, args.run)
        elif args.command == "report":
            from receipt_lab.report import report_run
            result = report_run(args.workspace, args.run)
        elif args.command == "export":
            from receipt_lab.exports import export_run
            result = export_run(args.workspace, args.run, args.output)
        elif args.command == "validate":
            from receipt_lab.exports import validate_export
            result = validate_export(args.output)
        elif args.action == "audit":
            from receipt_lab.sources import audit as audit_sources
            result = audit_sources(args.workspace, args.registry, network=args.network)
        else:
            from receipt_lab.sources import inspect_source
            result = inspect_source(args.workspace, args.source, args.input, args.limit)
        print(json.dumps(result, sort_keys=True))
        if args.command == "ocr" and result.get("failed", 0):
            return 6
        return 0
    except LabError as error:
        print(json.dumps({"error": error.code}), file=sys.stderr)
        return error.exit_code
    except OSError:
        print(json.dumps({"error": "filesystem_unavailable"}), file=sys.stderr)
        return 3
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print(json.dumps({"error": "invalid_artifact"}), file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
