"""Command line entry point for cnseeg-audit."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__


def build_parser():
    parser = argparse.ArgumentParser(
        prog="cnseeg-audit",
        description="Bring-your-own-data audit harness for EEG drug-effect models.",
    )
    parser.add_argument("--version", action="version", version="cnseeg-audit %s" % __version__)
    sub = parser.add_subparsers(dest="command")

    version = sub.add_parser("version", help="print the harness version")
    version.add_argument("--json", action="store_true", help="emit JSON")

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "version":
        if args.json:
            print(json.dumps({"name": "cnseeg-audit", "version": __version__}))
        else:
            print("cnseeg-audit %s" % __version__)
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
