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
        args = parser.parse_args(argv)
        if args.command == "init":
            result = initialize(args.workspace)
        elif args.action == "audit":
            from receipt_lab.sources import audit as audit_sources
            result = audit_sources(args.workspace, args.registry, network=args.network)
        else:
            from receipt_lab.sources import inspect_source
            result = inspect_source(args.workspace, args.source, args.input, args.limit)
        print(json.dumps(result, sort_keys=True))
        return 0
    except LabError as error:
        print(json.dumps({"error": error.code}), file=sys.stderr)
        return error.exit_code
    except OSError:
        print(json.dumps({"error": "filesystem_unavailable"}), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
