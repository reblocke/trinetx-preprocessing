"""Opt-in CLI for the versioned mortality companion and private source audit."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..builder import sha256
from .bundle import audit_mortality_source, build_mortality_v2, validate_mortality_v2


def main(command: str, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"trinetx-preprocessing {command}")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    if command in {"validate-mortality-v2", "validate-mortality-v3"}:
        parser.add_argument("--bundle", required=True, type=Path)
    if command == "validate-mortality-v3":
        parser.add_argument("--audit-dir", required=True, type=Path)
        parser.add_argument("--audit-manifest-sha256", required=True)
    args = parser.parse_args(argv)
    if command == "build-mortality-v3":
        from .v3_build import build_mortality_v3

        build_mortality_v3(args.config, args.output_dir, args.work_dir)
    elif command == "validate-mortality-v3":
        from .v3_validate import validate_mortality_v3

        validate_mortality_v3(
            args.config,
            args.bundle,
            args.output_dir,
            args.work_dir,
            audit_dir=args.audit_dir,
            expected_audit_manifest_sha256=args.audit_manifest_sha256,
        )
        receipt_hash = sha256(args.output_dir / "receipt.json")
        print(f"mortality_v3_validation_receipt_sha256={receipt_hash}")
    elif command == "validate-mortality-v2":
        validate_mortality_v2(args.config, args.bundle, args.output_dir, args.work_dir)
        receipt_hash = sha256(args.output_dir / "receipt.json")
        print(f"mortality_validation_receipt_sha256={receipt_hash}")
    elif command == "audit-mortality-encoding":
        from .encoding_source import audit_mortality_encoding

        audit_mortality_encoding(args.config, args.output_dir, args.work_dir)
    elif command == "build-mortality-v2":
        build_mortality_v2(args.config, args.output_dir, args.work_dir)
    else:
        audit_mortality_source(args.config, args.output_dir, args.work_dir)
    return 0
