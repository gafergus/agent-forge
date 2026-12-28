"""CLI Entrypoint for `agent-forge`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from agent_forge.builder import build_agent_from_spec, validate_agent_spec


def main() -> None:
    parser = argparse.ArgumentParser(prog="agent-forge", description="Build reliable production agents from agent_spec.yaml.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate an agent_spec.yaml file.")
    p_val.add_argument("--spec", type=Path, required=True)

    p_bld = sub.add_parser("build", help="Scaffold a production agent from agent_spec.yaml.")
    p_bld.add_argument("--spec", type=Path, required=True)
    p_bld.add_argument("--target", type=Path, required=True)

    args = parser.parse_args()
    if args.cmd == "validate":
        spec = yaml.safe_load(args.spec.read_text(encoding="utf-8")) or {}
        errs = validate_agent_spec(spec)
        print(json.dumps({"valid": len(errs) == 0, "errors": errs}, indent=2))
        if errs:
            raise SystemExit(1)
    elif args.cmd == "build":
        res = build_agent_from_spec(args.spec, args.target)
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
