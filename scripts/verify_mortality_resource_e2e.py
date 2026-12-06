#!/usr/bin/env python3
"""Compare mortality audits across patient partitions and an explicit memory budget."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import shutil
import sys
from fractions import Fraction
from pathlib import Path

from verify_mortality_v2_e2e import (
    FIXTURES,
    cli,
    config_for,
    digest,
    prepare_parent,
    prepare_source,
    scenario,
    write_json,
)

import trinetx_preprocessing

RECEIPT = "mortality_resource_e2e.json"
REPORTS = (
    "clinical_date_coverage",
    "fixed_denominator_scenarios",
    "group_risk_differences",
    "legacy_v2_reconciliation",
    "patient_evidence",
    "source_chronology",
)
COUNT_COLUMNS = (
    "encounters",
    "unique_patients",
    "denominator",
    "included_patients",
    "conflict_encounters",
)
RISK_COLUMNS = (
    "risk_lower",
    "risk_upper",
    "uniform_mean",
    "midpoint_mean",
    "legacy_mean",
)


def rows_for(replicates):
    # Distinct IDs spread these five patient families across the hash buckets.
    families = (
        ("P", "a", "2022-01-20", "202204|202204", 2, None, True),
        ("P", "b", "2022-02-01", "202204|202204", 3, None, True),
        ("Q", "a", "2022-01-20", "202204", 2, None, True),
        ("Q", "b", "2022-04-01", "202204", 3, None, False),
        ("N", "i", "2022-01-20", "", 2, None, True),
        ("D", "i", "2022-01-20", "202203", 3, 40, True),
        ("X", "i", "2022-01-20", "bad", 3, None, True),
    )
    return [
        dict(
            patient=f"{family}{n:07}",
            encounter=event,
            index=day,
            months=months,
            clinical="",
            candidate="",
            parent_setting=setting,
            legacy_offset=legacy,
            after_exclusion=after,
        )
        for n in range(replicates)
        for family, event, day, months, setting, legacy, after in families
    ]


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def require_equal(value, expected, label):
    if value == expected:
        return
    if "." in value or "." in expected or "e-" in value.lower():
        try:
            if math.isclose(
                float(value), float(expected), rel_tol=1e-11, abs_tol=1e-11
            ):
                return
        except ValueError:
            pass
    raise ValueError(
        f"Partitioned report differs for {label}: {value!r} vs {expected!r}"
    )


def verify_reports(root, replicates):
    for stem in REPORTS:
        name = stem + ".csv"
        first, many = (read_csv(root / case / name) for case in ("one", "many"))
        if len(first) != len(many):
            raise ValueError(f"{name} has different numbers of rows")
        for i, (a, b) in enumerate(zip(first, many, strict=True)):
            if a.keys() != b.keys():
                raise ValueError(f"{name} has different column names")
            for field in a:
                require_equal(a[field], b[field], (name, i, field))
    frozen = read_csv(root / "stress_oracle.csv")
    for label in ("one", "many"):
        matched = {}
        for row in read_csv(root / label / "fixed_denominator_scenarios.csv"):
            if row["days"] == "60" and row["dimension"] in ("overall", "setting"):
                key = (row["variant"], row["stratum"], row["scenario"])
                if key in matched:
                    raise ValueError(f"Duplicate stratum {key}")
                matched[key] = row
        for exp in frozen:
            key = tuple(exp[c] for c in ("variant", "stratum", "scenario"))
            obs = matched.pop(key)
            for field in COUNT_COLUMNS:
                require_equal(
                    obs[field], str(int(exp[field]) * replicates), (key, field)
                )
            for field in RISK_COLUMNS:
                val = str(float(Fraction(exp[field]))) if exp[field] else ""
                require_equal(obs[field], val, (key, field))
        if matched:
            raise ValueError(f"Unexpected 60-day strata {sorted(matched)}")


def inventory(root):
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Resource E2E inventory may not contain a symlink")
        if path.is_file() and path != root / RECEIPT:
            files[str(path.relative_to(root))] = {
                "bytes": path.stat().st_size,
                "sha256": digest(path),
            }
    return files


def verify(root, expected_hash=None):
    path = root / RECEIPT
    receipt = json.loads(path.read_text())
    if expected_hash and digest(path) != expected_hash:
        raise ValueError("Resource E2E receipt hash is stale")
    if (
        receipt["schema"] != "trinetx-mortality-resource-e2e-v1"
        or receipt["status"] != "passed"
        or receipt["exit_status"] != 0
        or receipt["files"] != inventory(root)
    ):
        raise ValueError("Mortality resource E2E run or evidence did not verify")
    if digest(root / "stress_oracle.csv") != digest(FIXTURES / "stress_oracle.csv"):
        raise ValueError("Frozen resource oracle differs from retained expectations")
    verify_reports(root, receipt["replicates"])
    return receipt


def main():
    from trinetx_preprocessing.combined_preprocessing.builder import (
        require_safe_output_location,
    )
    from trinetx_preprocessing.encounters.compatibility import no_symlinks

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path)
    parser.add_argument("--replicates", type=int, default=128)
    parser.add_argument("--partitions", type=int, default=7)
    parser.add_argument("--memory-limit-mib", type=int, default=128)
    parser.add_argument("--reference-memory-limit-mib", type=int, default=512)
    parser.add_argument("--require-installed", action="store_true")
    args = parser.parse_args()
    if (
        args.replicates < 1
        or not 2 <= args.partitions <= 1024
        or min(args.memory_limit_mib, args.reference_memory_limit_mib) < 64
    ):
        parser.error("Use positive replicates, at least 64 MiB and 2–1024 partitions")
    package = Path(trinetx_preprocessing.__file__).resolve()
    installed = (
        package.is_relative_to(Path(sys.prefix)) and "PYTHONPATH" not in os.environ
    )
    if args.require_installed and not installed:
        parser.error("Requires a noneditable installed wheel with PYTHONPATH removed")
    root = no_symlinks(args.artifact_dir.absolute()).resolve()
    require_safe_output_location(root)
    root.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(FIXTURES / "stress_oracle.csv", root / "stress_oracle.csv")
    result = {
        "schema": "trinetx-mortality-resource-e2e-v1",
        "command": sys.argv,
        "python": sys.version,
        "platform": platform.platform(),
        "installed_noneditable": installed,
        "replicates": args.replicates,
        "partitions": args.partitions,
        "memory_limit_mib": args.memory_limit_mib,
        "reference_memory_limit_mib": args.reference_memory_limit_mib,
        "runner_sha256": digest(Path(__file__)),
        "fixture_helpers_sha256": digest(
            Path(__file__).with_name("verify_mortality_v2_e2e.py")
        ),
    }
    try:
        rows = rows_for(args.replicates)
        database, sidecar = prepare_source(root, rows)
        parent, pins = prepare_parent(root, rows, sidecar)
        base = config_for(root, database, sidecar, parent, pins)
        for label, buckets, mib in (
            ("one", 1, args.reference_memory_limit_mib),
            ("many", args.partitions, args.memory_limit_mib),
        ):
            config = scenario(
                root,
                {**base, "partitions": buckets, "memory_limit_mib": mib},
                label,
                "2026-01-01",
            )
            cli(
                root,
                [
                    "audit-mortality-source",
                    "--config",
                    config,
                    "--output-dir",
                    root / label,
                    "--work-dir",
                    root / ("work-" + label),
                ],
            )
        verify_reports(root, args.replicates)
        result.update(status="passed", exit_status=0)
    except Exception as exc:
        import traceback

        traceback.print_exc()
        result.update(
            status="failed", exit_status=1, error=f"{type(exc).__name__}: {exc}"
        )
    result["files"] = inventory(root)
    write_json(root / RECEIPT, result)
    print(
        json.dumps(
            {"receipt_sha256": digest(root / RECEIPT), "status": result["status"]}
        )
    )
    return result["exit_status"]


if __name__ == "__main__":
    raise SystemExit(main())
