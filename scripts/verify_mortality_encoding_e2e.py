#!/usr/bin/env python3
"""Verify the paired death-month audit against invented, hand-calculated cases."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import runpy
import shutil
import sys
import traceback
from collections import Counter
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path

import yaml
from verify_mortality_resource_e2e import read_csv
from verify_mortality_v2_e2e import (
    ROOT,
    VARIANTS,
    append_csv,
    canonical_with_duplicate_cases,
    cli,
    config_for,
    digest,
    encounter_id,
    prepare_parent,
    scenario,
    write_json,
)

import trinetx_preprocessing

RECEIPT = "mortality_encoding_e2e.json"
FIXTURES = ROOT / "tests/fixtures/mortality_encoding"
PREFIX = "synthetic_encoding_patient_"
REPORTS = ("coverage", "gaps", "days", "windows", "bounds", "residuals")


def synthetic_cases():
    rows = []
    for item in read_csv(FIXTURES / "calendar_oracle.csv"):
        patient = item["patient"]
        rows.append(
            {
                "patient": PREFIX + patient,
                "encounter": item["encounter"],
                "index": item["index_day"],
                "months": "202301|202301" if patient == "D" else item["reported_month"],
                "raw_origin": "EHR" if patient == "D" else item["origin"],
                "gas": item["gas_on_index"],
                "after_exclusion": item["variant_membership"] == "FULL_AND_AFTER",
                "parent_setting": 3,
            }
        )
    for h in read_csv(FIXTURES / "horizon_oracle.csv"):
        if h["horizon"] == "60":
            rows.append(
                {
                    "patient": PREFIX + h["patient"],
                    "encounter": "i",
                    "index": h["index_day"],
                    "months": h["reported_month"],
                    "raw_origin": "EHR" if h["patient"] == "G" else "REGISTRY",
                    "gas": "arterial",
                    "parent_setting": 3,
                }
            )
    for patient, month, index in (
        ("blank", "", "2022-03-01"),
        ("invalid", "broken", "2022-03-01"),
        ("conflict", "202203|202204", "2022-03-01"),
        ("no_index", "202205", ""),
        ("no_link", "ABSENT", "2022-03-01"),
    ):
        rows.append(
            {
                "patient": PREFIX + patient,
                "encounter": "i",
                "index": index,
                "months": month,
                "raw_origin": "",
                "gas": "",
                "parent_setting": 2,
            }
        )
    return rows


def prepare_encoding_source(root, rows):
    from trinetx_preprocessing.combined_preprocessing.builder import build_preprocessed
    from trinetx_preprocessing.config import load_config

    raw = root / "raw-synthetic"
    shutil.copytree(ROOT / "tests/fixtures/example_data", raw)
    primary = next((raw / "Patient").glob("*.csv"))
    primary.write_text(primary.read_text().rstrip("\n") + ",death_date_source_id\n")
    patients = {r["patient"]: r for r in rows}
    append_csv(
        primary,
        (
            (
                p,
                "Female",
                "White",
                "Not Hispanic or Latino",
                1970,
                "West",
                r["months"].split("|")[0],
                r["raw_origin"],
            )
            for p, r in patients.items()
            if r["months"] != "ABSENT"
        ),
    )
    encounters, labs = [], []

    def add_encounter(p, enc, day, derived="F"):
        encounters.append((enc, p, day, day, "IMP", derived, derived, derived, "HCO"))

    def add_lab(p, enc, day, code, value="52", derived="F", text_value=""):
        labs.append(
            (p, enc, "LOINC", code, day, value, text_value, "mmHg", derived, "HCO")
        )

    for r in rows:
        if not r["index"]:
            continue
        p, enc, day = r["patient"], encounter_id(r), r["index"]
        add_encounter(p, enc, day, "T" if p == PREFIX + "E" else "F")
        if r["gas"]:
            add_lab(p, enc, day, "2019-8" if r["gas"] == "arterial" else "2021-4")
        if p == PREFIX + "A" and r["encounter"] == "j":
            add_lab(p, enc, day, "2019-8")
            add_lab(p, enc, day, "2021-4")  # duplicate venous result on that day
    for patient, day in (("B", "2024-02-01"), ("C", "2022-04-01")):
        p = PREFIX + patient
        enc = p + "_nonindex"
        add_encounter(p, enc, day)
        add_lab(p, enc, day, "32771-8", value="34")
    p = PREFIX + "C"
    add_lab(p, p + "_i", "2022-03-29", "2021-4")
    add_lab(p, "", "2022-03-30", "2019-8")
    p = PREFIX + "F"
    # These post-index measurements cannot supply a measured arterial/venous
    # PCO2 date. Check the candidate mix in the retained synthetic input.
    for code, value, derived, txt in (
        ("11557-6", "55", "F", ""),
        ("2019-8", "", "F", "TEST CANCELED"),
        ("2026-3", "28", "F", ""),
        ("2021-4", "55", "T", ""),
    ):
        add_lab(p, p + "_i", "2022-07-01", code, value, derived, txt)
    append_csv(next((raw / "Encounter").glob("*.csv")), encounters)
    append_csv(next((raw / "Lab Results").glob("*.csv")), labs)

    config_path = root / "upstream.yaml"
    write_config = runpy.run_path(str(ROOT / "scripts/run_synthetic_example.py"))[
        "write_config"
    ]
    write_config(config_path, raw, root / "legacy-work", root / "canonical")
    config = yaml.safe_load(config_path.read_text())
    config["combined"]["concept_sets_dir"] = str(ROOT / "config/concept_sets")
    config_path.write_text(yaml.safe_dump(config))
    result = build_preprocessed(load_config(config_path), strict=True)
    return canonical_with_duplicate_cases(root, config, result, patients)


def inventory(root, exclude=None):
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlink in retained synthetic evidence: {path}")
        if path.is_file() and path != exclude:
            files[str(path.relative_to(root))] = digest(path)
    return files


def table(output, name):
    return read_csv(output / f"encoding_{name}.csv")


def selected(records, **filters):
    return [r for r in records if all(r[k] == str(v) for k, v in filters.items())]


def require(got, want, context):
    if got != want:
        raise ValueError(f"{context}: expected {want!r}, got {got!r}")


def one(records, **filters):
    matches = selected(records, **filters)
    require(len(matches), 1, filters)
    return matches[0]


def close(got, want, context):
    if not math.isclose(
        float(got), float(Fraction(want)), rel_tol=1e-10, abs_tol=1e-10
    ):
        raise ValueError(f"{context}: expected {want}, got {got}")


# The primary patient view uses A's first index; the encounter view in
# FULL_DATA also has its March index. Numerical distances here were counted
# on a calendar independently of the program generating summaries.
def check_days(output, variant, grain):
    rows = read_csv(FIXTURES / "calendar_oracle.csv")
    if (variant, grain) != ("FULL_DATA", "encounter"):
        rows = [r for r in rows if r["variant_membership"] == "FULL_AND_AFTER"]
    origins = {"EHR": "EHR", "REGISTRY": "Death Registry", "MIXED": "Mixed"}
    index_days = [
        (
            origins[r["origin"]],
            int(r["index_gap"]),
            int(r["prior_days_after_end"]),
            int(r["reported_days_after_end"]),
        )
        for r in rows
    ]
    horizon_only = [("EHR", 3, -70, -100), ("Death Registry", 4, -89, -120)]
    index_days.extend(horizon_only)
    latest = [
        ("EHR", 0, 1, -30),
        ("Death Registry", -1, 32, 1),
        ("Death Registry", -3, 91, 60),
        *horizon_only,
    ]
    if (variant, grain) == ("FULL_DATA", "encounter"):
        latest.append(("EHR", 0, 1, -30))
    for role, expected in (("index", index_days), ("latest_gas", latest)):
        records = selected(
            table(output, "days"), variant=variant, grain=grain, anchor_role=role
        )
        got = Counter()
        for r in records:
            if r["month_gap"] == "":
                continue
            k = (
                r["death_origin"],
                int(r["month_gap"]),
                int(r["prior_days_after_end"]),
                int(r["reported_days_after_end"]),
            )
            if k in got:
                raise ValueError(f"Nonunique exact-day group for {role}: {k}")
            got[k] = int(r["units"])
        require(got, Counter(expected), (variant, grain, role, "exact day distances"))
        groups = selected(
            table(output, "gaps"),
            variant=variant,
            grain=grain,
            anchor_role=role,
            dimension="overall",
            stratum="all",
        )
        got_gaps = {
            int(r["month_gap"]): int(r["units"]) for r in groups if r["month_gap"]
        }
        require(
            got_gaps,
            Counter(t[1] for t in expected),
            (variant, grain, role, "month gaps"),
        )


def window_cases(horizon):
    # One row per calendar case. For E the accepted index has no independent
    # verified gas/acute anchor. Twenty-one days of April are at/after April 10.
    expected = {
        "A": ("contradiction", "definite", "definite"),
        "B": ("contradiction", "contradiction", "unresolved"),
        "C": ("contradiction", "contradiction", "unresolved"),
        "D": (
            "definite",
            "possible" if horizon == 60 else "definite",
            "possible" if horizon == 60 else "definite",
        ),
        "E": ("before", "possible", "possible"),
        "F": (
            "definite",
            "possible" if horizon == 60 else "definite",
            "possible" if horizon == 60 else "definite",
        ),
        "blank": ("no_record", "no_record", "no_record"),
        "invalid": ("invalid_source", "invalid_source", "unresolved"),
        "conflict": ("invalid_source", "invalid_source", "unresolved"),
        "no_link": ("invalid_source", "invalid_source", "unresolved"),
        "no_index": ("missing_index", "missing_index", "unresolved"),
    }
    for h in read_csv(FIXTURES / "horizon_oracle.csv"):
        if int(h["horizon"]) == horizon:
            expected[h["patient"]] = (h["prior_state"], h["reported_state"], "possible")
    return expected


def check_windows(output, variant, grain):
    windows, bounds = table(output, "windows"), table(output, "bounds")
    for horizon in (60, 90):
        states = list(window_cases(horizon).values())
        if (variant, grain) == ("FULL_DATA", "encounter"):
            states.append(("contradiction", "definite", "definite"))
        base = dict(variant=variant, grain=grain, horizon=horizon)
        overall = selected(windows, **base, dimension="overall", stratum="all")
        actual = Counter()
        for r in overall:
            k = tuple(r[c] for c in ("prior_state", "reported_state", "union_state"))
            if k in actual:
                raise ValueError(f"Paired states repeated {k}")
            actual[k] = int(r["units"])
        require(
            actual, Counter(states), (variant, grain, horizon, "paired outcome states")
        )
        all_bounds = selected(bounds, **base, dimension="overall", stratum="all")
        require(len(all_bounds), 3, (variant, grain, horizon, "conventions"))
        for r in all_bounds:
            require(
                int(r["denominator"]),
                len(states),
                (base, r["convention"], "denominator"),
            )
        # Hand-counted captured-death bounds on all 13 patients. A's second
        # encounter adds [0,1] in the prior scenario and [1,1] in the others.
        limits = (
            {
                "prior_month": (2, 11),
                "reported_month": (1, 10),
                "either_month": (1, 12),
            }
            if horizon == 60
            else {
                "prior_month": (4, 11),
                "reported_month": (3, 12),
                "either_month": (3, 12),
            }
        )
        for r in all_bounds:
            kind = r["convention"]
            low, high = limits[kind]
            if (variant, grain) == ("FULL_DATA", "encounter"):
                low += kind != "prior_month"
                high += 1
            require(
                (int(r["lower_events"]), int(r["upper_events"])),
                (low, high),
                (base, kind, "captured event bounds using the full denominator"),
            )
        # A raw source and calendar month isolate each precomputed fractional
        # probability without requiring private row outputs from the audit.
        for item in read_csv(FIXTURES / "horizon_oracle.csv"):
            if int(item["horizon"]) != horizon:
                continue
            origin = "EHR" if item["patient"] == "G" else "Death Registry"
            rare = dict(
                dimension="death_origin_calendar_month", stratum=origin + "|2022-01"
            )
            row = one(windows, **base, **rare)
            for convention in ("prior", "reported"):
                require(
                    row[convention + "_state"],
                    item[convention + "_state"],
                    (base, rare),
                )
                require(int(row[convention + "_prob_n"]), 1, (base, rare, "evaluable"))
                close(
                    row[convention + "_prob_uniform_sum"],
                    item[convention + "_uniform"],
                    (base, rare, convention),
                )
        uncertain = one(
            windows,
            **base,
            dimension="death_origin_calendar_month",
            stratum="EHR|2022-04",
        )
        require(
            (uncertain["prior_state"], uncertain["reported_state"]),
            ("before", "possible"),
            "unverified index",
        )
        close(
            uncertain["reported_prob_uniform_sum"],
            "21/30",
            "survival unverified across index",
        )


def check_coverage_residuals(output, variant, grain):
    base = dict(variant=variant, grain=grain)
    coverage = selected(table(output, "coverage"), **base)
    extra = int((variant, grain) == ("FULL_DATA", "encounter"))
    units = sum(int(r["units"]) for r in coverage)
    require(units, 13 + extra, (base, "all accepted charts"))
    counts = Counter()
    for r in coverage:
        counts[r["record_state"]] += int(r["units"])
    require(
        counts,
        {
            "valid": 9 + extra,
            "no_record": 1,
            "malformed": 1,
            "conflicting": 1,
            "source_unavailable": 1,
        },
        (base, "death source record states"),
    )
    gas_modality = Counter()
    for row in coverage:
        if row["index_evidence"] == "gas_on_index":
            gas_modality[row["index_gas_modality"]] += int(row["units"])
    expected = {"arterial": 4, "venous": 1}
    if extra:
        expected["both"] = 1
    require(gas_modality, expected, (base, "same-patient same-encounter index gas"))
    for modality in ("arterial", "venous", "both"):
        for row in selected(coverage, index_gas_modality=modality):
            require(
                row["index_evidence"],
                "gas_on_index",
                (base, modality, "index evidence"),
            )
    residuals = selected(
        table(output, "residuals"), **base, dimension="overall", stratum="all"
    )
    expected = {
        ("before_reported_month", 0, 0): 2,
        ("inside_reported_month", 1, 0): 1 + extra,
        ("after_reported_month", 1, 1): 1,
        ("after_reported_month", 0, 4): 1,
        ("no_gas", 0, 0): 4,
    }
    observed = Counter()
    for r in residuals:
        observed[
            (
                r["gas_residual"],
                int(r["gas_days_in_reported_month"]),
                int(r["gas_days_after_reported_month"]),
            )
        ] += int(r["units"])
        if r["gas_residual"] == "inside_reported_month":
            require(r["latest_gas_day_in_m"], "1", (base, "deduplicated ABG and VBG"))
        if r["gas_residual"] == "after_reported_month":
            linked, unlinked = (
                (2, 1) if int(r["gas_days_after_reported_month"]) == 4 else (1, 0)
            )
            require(
                int(r["linked_gas_encounters_after_month"]),
                linked,
                (base, "distinct linked encounters"),
            )
            require(
                int(r["unlinked_gas_days_after_month"]),
                unlinked,
                (base, "unlinked gas days"),
            )
    require(observed, expected, (base, "residual patient days"))


def verify_reports(root):
    for label in ("one", "many"):
        output = root / label
        manifest = json.loads((output / "audit_manifest.json").read_text())
        require(
            manifest["scope"], "private_mortality_encoding_comparison", "audit scope"
        )
        registered = {f"encoding_{name}.csv" for name in REPORTS} | {
            "investigator_report.md"
        }
        require(
            set(manifest["outputs"]),
            registered,
            (label, "complete aggregate inventory"),
        )
        require(
            {p.name for p in output.iterdir()},
            registered | {"audit_manifest.json"},
            (label, "private aggregate file set"),
        )
        for name in registered:
            item = output / name
            require(
                manifest["outputs"][name],
                {"bytes": item.stat().st_size, "sha256": digest(item)},
                (label, name, "receipt"),
            )
            if PREFIX in item.read_text():
                raise ValueError(f"Synthetic patient/encounter key leaked into {name}")
        for variant in VARIANTS:
            for grain in ("patient", "encounter"):
                check_days(output, variant, grain)
                check_windows(output, variant, grain)
                check_coverage_residuals(output, variant, grain)
    for name in REPORTS:
        file = f"encoding_{name}.csv"
        require(
            digest(root / "many" / file),
            digest(root / "one" / file),
            (file, "partition equivalence"),
        )


def build(root):
    rows = synthetic_cases()
    db, sidecar = prepare_encoding_source(root, rows)
    parent, trust = prepare_parent(root, rows, sidecar)
    config = config_for(root, db, sidecar, parent, trust)
    protected = (db.parent, parent, root / "canonical", root / "raw-multiple-records")
    baseline = [inventory(path) for path in protected]

    def arguments(cfg, label):
        return [
            "audit-mortality-encoding",
            "--config",
            cfg,
            "--output-dir",
            root / label,
            "--work-dir",
            root / ("work-" + label),
        ]

    for label, buckets in (("one", 1), ("many", 7)):
        cfg = scenario(root, {**config, "partitions": buckets}, label, None)
        cli(root, arguments(cfg, label))
    verify_reports(root)
    cli(root, arguments(root / "config-many.yaml", "many"), success=False)
    stale = scenario(
        root, {**config, "source_manifest_sha256": "0" * 64}, "stale", None
    )
    cli(root, arguments(stale, "refused"), success=False)
    require((root / "refused").exists(), False, "stale input pin published output")
    require(
        [inventory(path) for path in protected],
        baseline,
        "source and accepted parent identity",
    )
    return {"inputs_unchanged": True}


def verify(root, expected_hash=None):
    path = root / RECEIPT
    if expected_hash is not None:
        require(digest(path), expected_hash, "E2E receipt pin")
    receipt = json.loads(path.read_text())
    require(
        (
            receipt["schema"],
            receipt["status"],
            receipt["exit_status"],
            receipt["inputs_unchanged"],
        ),
        ("trinetx-mortality-encoding-e2e-v1", "passed", 0, True),
        "passing retained E2E",
    )
    require(inventory(root, path), receipt["files"], "retained inventory")
    require(inventory(root / "oracle"), inventory(FIXTURES), "frozen synthetic oracle")
    verify_reports(root)
    return receipt


def main():
    from trinetx_preprocessing.combined_preprocessing.builder import (
        require_safe_output_location,
    )
    from trinetx_preprocessing.encounters.compatibility import no_symlinks

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path)
    parser.add_argument("--require-installed", action="store_true")
    args = parser.parse_args()
    package = Path(trinetx_preprocessing.__file__).resolve()
    installed = (
        package.is_relative_to(Path(sys.prefix)) and "PYTHONPATH" not in os.environ
    )
    if args.require_installed and not installed:
        parser.error("Use a noneditable installed wheel with PYTHONPATH removed")
    root = no_symlinks(args.artifact_dir.absolute()).resolve()
    require_safe_output_location(root)
    root.mkdir(parents=True, exist_ok=False)
    receipt = {
        "schema": "trinetx-mortality-encoding-e2e-v1",
        "command": sys.argv,
        "platform": platform.platform(),
        "python": sys.version,
        "package": str(package),
        "installed_noneditable": installed,
        "versions": {
            p: version(p)
            for p in ("trinetx-preprocessing", "duckdb", "pyarrow", "pandas")
        },
        "source": {
            p: digest(ROOT / p)
            for p in (
                "scripts/verify_mortality_encoding_e2e.py",
                "scripts/verify_mortality_v2_e2e.py",
                "scripts/verify_mortality_resource_e2e.py",
                "scripts/run_synthetic_example.py",
                "scripts/verify_encounter_reader_e2e.py",
                "pyproject.toml",
                "uv.lock",
            )
        },
    }
    try:
        shutil.copytree(FIXTURES, root / "oracle")
        receipt.update(build(root), status="passed", exit_status=0)
    except Exception as exc:
        traceback.print_exc()
        receipt.update(
            status="failed", exit_status=1, error=f"{type(exc).__name__}: {exc}"
        )
    receipt["files"] = inventory(root, root / RECEIPT)
    write_json(root / RECEIPT, receipt)
    print(
        json.dumps(
            {"receipt_sha256": digest(root / RECEIPT), "status": receipt["status"]}
        )
    )
    return receipt["exit_status"]


if __name__ == "__main__":
    raise SystemExit(main())
