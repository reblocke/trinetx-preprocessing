#!/usr/bin/env python3
"""Check frozen synthetic mortality cases through the public interfaces."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import runpy
import shutil
import subprocess
import sys
from datetime import date
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import yaml

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/mortality_v2"
VARIANTS = ("FULL_DATA", "AFTER_EXCLUSION")
RECEIPT = "mortality_e2e.json"
PREFIX = "mortality_v2_"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def fixture_rows(name="oracle.csv"):
    with (FIXTURES / name).open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if name == "oracle.csv":
        rows.extend(fixture_rows("source_cases.csv"))
    return rows


def encounter_id(row):
    return f"{row['patient']}_{row['encounter']}"


def key(row):
    return row["patient"], encounter_id(row)


def append_csv(path, rows):
    with path.open("a", newline="") as stream:
        csv.writer(stream, lineterminator="\n").writerows(rows)


def prepare_source(root, rows):
    from trinetx_preprocessing.combined_preprocessing.builder import build_preprocessed
    from trinetx_preprocessing.config import load_config

    raw = root / "raw-synthetic"
    shutil.copytree(ROOT / "tests/fixtures/example_data", raw)
    # The synthetic raw export includes an optional origin column absent from
    # the frozen canonical patient schema. Exercise the audit-only header path.
    primary = next((raw / "Patient").glob("*.csv"))
    primary.write_text(primary.read_text().rstrip("\n") + ",death_date_source_id\n")
    patients = {r["patient"]: r for r in rows}
    append_csv(
        next((raw / "Patient").glob("*.csv")),
        (
            (
                p,
                "Female",
                "White",
                "Not Hispanic or Latino",
                1970,
                "West",
                word,
                "REGISTRY" if word else "",
            )
            for p, r in patients.items()
            if r["months"] not in ("ABSENT", "NO_COLUMN")
            for word in r["months"].split("|")[:1]
        ),
    )
    encounters = []
    for r in rows:
        p = r["patient"]
        if r["index"]:
            derived = "T" if p == "unverified" else "F"
            encounters.append(
                (
                    encounter_id(r),
                    p,
                    r.get("raw_start") or r["index"],
                    r["index"],
                    r.get("setting") or "IMP",
                    r["start_derived"] if r.get("raw_start") else derived,
                    "F",
                    r["encounter_derived"] if r.get("raw_start") else derived,
                    r.get("source_id") or "HCO",
                )
            )
        for role in ("clinical", "candidate"):
            if r[role]:
                derived = "F" if role == "clinical" else "T"
                encounters.append(
                    (
                        f"{p}_{role}",
                        p,
                        r[role],
                        r[role],
                        "EMER",
                        derived,
                        derived,
                        derived,
                        "HCO",
                    )
                )
    append_csv(next((raw / "Encounter").glob("*.csv")), encounters)
    config_path = root / "upstream.yaml"
    write = runpy.run_path(str(ROOT / "scripts/run_synthetic_example.py"))[
        "write_config"
    ]
    write(config_path, raw, root / "legacy-work", root / "canonical")
    config = yaml.safe_load(config_path.read_text())
    config["combined"]["concept_sets_dir"] = str(ROOT / "config/concept_sets")
    config_path.write_text(yaml.safe_dump(config))
    result = build_preprocessed(load_config(config_path), strict=True)
    return canonical_with_duplicate_cases(root, config, result, patients)


def canonical_with_duplicate_cases(root, base, reference, patients):
    """Package a second synthetic source with documented duplicate raw records.

    The legacy demographics lookup prohibits repeated patients. Its complete
    published baseline remains untouched. The cohort-source writer and database
    packager can represent repeated raw source rows in a fresh fixture.
    """
    import pandas as pd

    from trinetx_preprocessing.combined_preprocessing.builder import (
        _compatibility_hashes,
    )
    from trinetx_preprocessing.combined_preprocessing.database import (
        create_combined_database,
        write_combined_manifest,
    )
    from trinetx_preprocessing.combined_preprocessing.elements import (
        ElementCaptureWriter,
    )
    from trinetx_preprocessing.config import load_config
    from trinetx_preprocessing.work_manifest import initialize_work_manifest

    raw = root / "raw-multiple-records"
    shutil.copytree(Path(base["data_dir"]), raw)
    path = next((raw / "Patient").glob("*.csv"))
    append_csv(
        path,
        (
            (
                p,
                "Female",
                "White",
                "Not Hispanic or Latino",
                1970,
                "West",
                word,
                "EHR" if p == "agree" else "REGISTRY",
            )
            for p, r in patients.items()
            for word in r["months"].split("|")[1:]
        ),
    )
    missing_column = raw / "Patient/patient_missing_field.csv"
    append_csv(
        missing_column,
        [
            [
                "patient_id",
                "sex",
                "race",
                "ethnicity",
                "year_of_birth",
                "patient_regional_location",
            ],
            [
                "linked_missing_field",
                "Female",
                "White",
                "Not Hispanic or Latino",
                1970,
                "West",
            ],
        ],
    )
    fixture = {
        **base,
        "data_dir": str(raw),
        "work_dir": str(root / "fixture-work"),
        "output_dir": str(root / "canonical-multiple-records"),
    }
    config_path = root / "upstream-multiple-records.yaml"
    config_path.write_text(yaml.safe_dump(fixture))
    config = load_config(config_path)
    initialize_work_manifest(config)
    for pattern in ("combined_*.csv", "analysis_*_availability.csv"):
        for item in Path(base["work_dir"]).glob(pattern):
            shutil.copyfile(item, config.work_dir / item.name)
    with ElementCaptureWriter(config, "patient", include_all=True) as writer:
        for source in (path, missing_column):
            writer.add_chunk(
                pd.read_csv(
                    source, dtype="string", keep_default_na=False, na_values=[""]
                ),
                source_path=source,
            )
    database = config.output_dir / config.combined.database_name
    reference_dir = reference.database_path.parent
    manifest = create_combined_database(
        config,
        database,
        compatibility_hashes=_compatibility_hashes(reference_dir),
        compatibility_output_dir=reference_dir,
    )
    return database, write_combined_manifest(config, manifest)


def selected_rows(rows, variant):
    # An exclusion specific to this invented parent makes alternative variants
    # distinguishable. The repeat_conflict b key exists only in FULL_DATA.
    if variant == "FULL_DATA":
        return rows
    return [
        r
        for r in rows
        if r.get("after_exclusion", True)
        and (r["patient"], r["encounter"]) != ("repeat_conflict", "b")
    ]


def prepare_parent(root, rows, sidecar):
    from trinetx_preprocessing.encounters.acceptance import load_artifact_contract
    from trinetx_preprocessing.encounters.reader import read_encounters

    helpers = runpy.run_path(str(ROOT / "scripts/verify_encounter_reader_e2e.py"))
    bundle, trust = helpers["build_fixture"](root)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["source_manifest_sha256"] = digest(sidecar)
    write_json(manifest_path, manifest)
    offsets = {"feb": 40, "march": 71, "indexmonth": -19, "older": -50}
    for variant in VARIANTS:
        selected = selected_rows(rows, variant)
        schema = load_artifact_contract()["features"][variant]
        legacy_offsets = [
            r.get("legacy_offset", offsets.get(r["patient"])) for r in selected
        ]
        populated = {
            "encounter_type": [r.get("parent_setting") for r in selected],
            "patient_id": [r["patient"] for r in selected],
            "encounter_id": [encounter_id(r) for r in selected],
            "pat_enc_hash": [f"{r['patient']}-{encounter_id(r)}" for r in selected],
            "encounter_anchor_date": [
                date.fromisoformat(r["index"]) if r["index"] else None for r in selected
            ],
            # Deliberately recognizable frozen legacy numbers. These columns
            # are opaque to prospective phenotype classification.
            "death_date": legacy_offsets,
            "died": [float(offset is not None) for offset in legacy_offsets],
            "months_death_or_cens": [42.0 for r in selected],
        }
        pq.write_table(
            pa.table(
                {
                    name: (
                        pa.array(
                            populated[name], type=helpers["_arrow_type"](type_name)
                        )
                        if name in populated
                        else pa.nulls(
                            len(selected), type=helpers["_arrow_type"](type_name)
                        )
                    )
                    for name, type_name in schema.items()
                }
            ),
            bundle / f"encounter_features_{variant.lower()}.parquet",
        )
    helpers["_rebind_synthetic_acceptance"](bundle, trust)
    cols = ["patient_id", "encounter_id", "death_date", "died", "months_death_or_cens"]
    for variant in VARIANTS:
        parent = read_encounters(bundle, variant=variant, columns=cols, **trust)
        assert parent.months_death_or_cens.tolist() == [42.0] * len(
            selected_rows(rows, variant)
        )
    return bundle, trust


def config_for(root, database, sidecar, bundle, trust):
    metadata = json.loads(sidecar.read_text())
    return {
        "database": str(database),
        "raw_input_root": str(root / "raw-multiple-records"),
        "source_database_sha256": digest(database),
        "source_manifest_sha256": digest(sidecar),
        "catalog_sha256": metadata["cohort_source_catalog_sha256"],
        "parent_bundle": str(bundle),
        "parent_receipt": str(trust["receipt_path"]),
        "parent_receipt_sha256": trust["expected_receipt_sha256"],
        "parent_validation_report": str(trust["validation_report_path"]),
        "partitions": 2,
        "memory_limit_mib": 512,
    }


def scenario(root, config, label, cutoff):
    changed = dict(config)
    if cutoff:
        path = root / f"coverage-{label}.json"
        write_json(
            path,
            {
                "source_manifest_sha256": config["source_manifest_sha256"],
                "admin_cutoff": cutoff,
                "provenance": "Synthetic mortality fixture snapshot",
            },
        )
        changed.update(coverage_receipt=str(path), coverage_receipt_sha256=digest(path))
    path = root / f"config-{label}.yaml"
    path.write_text(yaml.safe_dump(changed))
    return path


def cli(root, args, *, success=True, error=None):
    command = [sys.executable, "-m", "trinetx_preprocessing", *map(str, args)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    with (root / "commands.jsonl").open("a") as stream:
        stream.write(
            json.dumps(
                {
                    "command": command,
                    "returncode": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                }
            )
            + "\n"
        )
    if (result.returncode == 0) != success:
        raise AssertionError(
            f"Unexpected exit {result.returncode}: {command}\n"
            f"{result.stderr[-4000:]}\n{result.stdout[-1000:]}"
        )
    if error and error not in result.stderr:
        raise AssertionError(f"Expected refusal containing {error!r}: {result.stderr}")


def build_read(root, config_path, label, *, audit=False):
    output = root / f"product-{label}"
    validation = root / f"validation-{label}"
    work = root / f"work-{label}"
    base = ["--config", config_path, "--work-dir", work]
    cli(root, ["build-mortality-v2", *base, "--output-dir", output])
    cli(
        root,
        [
            "validate-mortality-v2",
            *base,
            "--bundle",
            output,
            "--output-dir",
            validation,
        ],
    )
    if audit:
        audit_dir = root / ("audit" if label == "full" else f"audit-{label}")
        cli(root, ["audit-mortality-source", *base, "--output-dir", audit_dir])
    trust = {
        "receipt_path": validation / "receipt.json",
        "expected_receipt_sha256": digest(validation / "receipt.json"),
        "validation_report_path": validation / "validation.json",
    }
    return output, trust


def read_public(output, trust, variant):
    from trinetx_preprocessing.encounters.mortality import open_mortality_v2

    with open_mortality_v2(output, variant=variant, **trust) as reader:
        batches = list(reader.iter_batches(batch_size=7))
    records = pa.Table.from_batches(batches).to_pylist()
    result = {(r["patient_id"], r["encounter_id"]): r for r in records}
    assert len(result) == len(records), "Duplicate companion encounter"
    return result


def expected_number(word):
    return float(Fraction(word)) if word else None


def assert_horizon(actual, expected, h=60):
    for suffix, key_name in (
        ("state", "state"),
        ("lower", "lower"),
        ("upper", "upper"),
        ("prob_uniform", "probability"),
        ("midpoint", "midpoint"),
    ):
        wanted = (
            expected[key_name]
            if suffix == "state"
            else expected_number(expected[key_name])
        )
        got = actual[f"{PREFIX}{h}d_{suffix}"]
        assert got == wanted, (actual["patient_id"], h, suffix, got, wanted)


def check_oracle(data, rows):
    assert set(data) == {key(r) for r in rows}
    for wanted in rows:
        got = data[key(wanted)]
        if wanted.get("index_verified"):
            assert got[PREFIX + "index_verified"] == bool(
                int(wanted["index_verified"])
            ), key(wanted)
        assert_horizon(got, wanted)
        assert got[PREFIX + "death_source"] is None
        if wanted["patient"] in ("missing", "linked_missing_field"):
            assert got[PREFIX + "patient_linked"] == (
                wanted["patient"] == "linked_missing_field"
            )
        if wanted["patient"] == "candidate":
            assert got[PREFIX + "candidate_contradiction"] is True
            assert got[PREFIX + "verified_contradiction"] is False
        assert got[PREFIX + "death_record_state"] == wanted["record_state"], key(wanted)
        for name, field in (
            ("death_date_lower_raw", "raw_lower"),
            ("death_date_upper_raw", "raw_upper"),
            ("death_date_lower", "bound"),
        ):
            # A constrained bound can remain available without an evaluable
            # index. Compare a specified constrained value or any raw value.
            if field == "bound" and not wanted[field]:
                continue
            expected = date.fromisoformat(wanted[field]) if wanted[field] else None
            assert got[PREFIX + name] == expected, (
                key(wanted),
                name,
                got[PREFIX + name],
                expected,
            )
        if wanted["survival"]:
            assert got[PREFIX + "60d_survival_confirmed"] == bool(
                int(wanted["survival"])
            ), key(wanted)
        for h in (30, 60, 90, 365):
            lo, hi, p, mid = (
                got[f"{PREFIX}{h}d_{s}"]
                for s in ("lower", "upper", "prob_uniform", "midpoint")
            )
            if lo is None:
                assert (hi, p, mid) == (None, None, None), (key(wanted), h)
            else:
                assert 0 <= lo <= p <= hi <= 1 and lo <= mid <= hi, (key(wanted), h)
    # One shared latent draw, unlike independent encounter Bernoulli draws.
    draw = date(2022, 3, 25)
    for which, expected in (("a", False), ("b", True)):
        row = data[("repeat", "repeat_" + which)]
        assert (
            row[PREFIX + "death_date_lower"] <= draw <= row[PREFIX + "death_date_upper"]
        )
        assert (0 <= (draw - row[PREFIX + "index_date"]).days <= 60) == expected
    # Three independently calculated secondary windows for March mortality.
    march = data[("march", "march_i")]
    assert tuple(march[f"{PREFIX}{h}d_prob_uniform"] for h in (30, 90, 365)) == (
        0,
        1,
        1,
    )


def inventory(root):
    return {
        str(p.relative_to(root)): {"bytes": p.stat().st_size, "sha256": digest(p)}
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name != RECEIPT
    }


def run(root):
    rows = fixture_rows()
    database, sidecar = prepare_source(root, rows)
    bundle, parent_trust = prepare_parent(root, rows, sidecar)
    config = config_for(root, database, sidecar, bundle, parent_trust)
    baseline = {
        name: inventory(path)
        for name, path in (
            ("canonical", database.parent),
            ("parent", bundle),
            ("legacy", root / "canonical"),
        )
    }
    config_path = scenario(root, config, "full", "2026-01-01")
    out, trust = build_read(root, config_path, "full", audit=True)
    expected = {}
    for variant in VARIANTS:
        expected[variant] = read_public(out, trust, variant)
        check_oracle(expected[variant], selected_rows(rows, variant))
    check_join(bundle, parent_trust, out, trust)
    check_audit(root / "audit", rows)
    check_captured_timing(root / "audit", rows, complete=True)
    cases = fixture_rows("coverage.csv")
    for i, cutoff in enumerate(dict.fromkeys(r["cutoff"] for r in cases)):
        label = f"coverage-{i}"
        path = scenario(root, config, label, cutoff)
        product, pins = build_read(root, path, label, audit=not cutoff)
        if not cutoff:
            check_captured_timing(root / f"audit-{label}", rows, complete=False)
        actual = read_public(product, pins, "FULL_DATA")
        for case in cases:
            if case["cutoff"] == cutoff:
                assert_horizon(actual[(case["patient"], case["patient"] + "_i")], case)
    repeat = root / "permuted-parent"
    repeat.mkdir()
    permuted_parent, permuted_trust = prepare_parent(
        repeat, list(reversed(rows)), sidecar
    )
    permuted = config_for(root, database, sidecar, permuted_parent, permuted_trust)
    alternate = scenario(root, {**permuted, "partitions": 3}, "alternate", "2026-01-01")
    alternate_product, pins = build_read(root, alternate, "alternate")
    for variant in VARIANTS:
        assert read_public(alternate_product, pins, variant) == expected[variant]
    index_only = scenario(
        root, {**config, "evidence_policy": "index_only_v1"}, "index-only", "2026-01-01"
    )
    product, index_trust = build_read(root, index_only, "index-only")
    indexed = read_public(product, index_trust, "FULL_DATA")
    for patient in ("midmarch", "posth", "contradiction"):
        case = indexed[(patient, patient + "_i")]
        assert case[PREFIX + "60d_prob_uniform"] == 21 / 31
        assert not case[PREFIX + "chronology_conflict"]
    assert indexed[("repeat_conflict", "repeat_conflict_a")][
        PREFIX + "chronology_conflict"
    ]
    test_rejections(root, config_path, out, trust)
    assert {
        name: inventory(path)
        for name, path in (
            ("canonical", database.parent),
            ("parent", bundle),
            ("legacy", root / "canonical"),
        )
    } == baseline
    return {
        "encounters": {v: len(d) for v, d in expected.items()},
        "legacy_unchanged": True,
    }


def test_rejections(root, config_path, product, trust):
    import pytest

    from trinetx_preprocessing.encounters.mortality import open_mortality_v2

    with pytest.raises((ValueError, RuntimeError)):
        open_mortality_v2(product, variant="unknown", **trust)
    with pytest.raises((ValueError, RuntimeError)):
        open_mortality_v2(
            product,
            variant="FULL_DATA",
            **{**trust, "expected_receipt_sha256": "0" * 64},
        )
    cli(
        root,
        [
            "build-mortality-v2",
            "--config",
            config_path,
            "--output-dir",
            product,
            "--work-dir",
            root / "reuse-work",
        ],
        success=False,
    )
    config = yaml.safe_load(config_path.read_text())
    invalid = root / "bad-parent.yaml"
    invalid.write_text(yaml.safe_dump({**config, "parent_receipt_sha256": "0" * 64}))
    cli(
        root,
        [
            "validate-mortality-v2",
            "--config",
            invalid,
            "--bundle",
            product,
            "--output-dir",
            root / "bad-validation",
            "--work-dir",
            root / "bad-work",
        ],
        success=False,
    )
    # A caller may provide mutually inconsistent, individually pinned synthetic
    # inputs. Reconciliation must still compare original CSV tokens by row.
    import duckdb

    database = Path(config["database"])
    alternate_db_root = root / "altered-source"
    shutil.copytree(database.parent, alternate_db_root)
    alternate_db = alternate_db_root / database.name
    with duckdb.connect(str(alternate_db)) as con:
        con.execute(
            "UPDATE source_patient SET month_year_death='202210' WHERE patient_id='feb'"
        )
    sidecar = alternate_db_root / "trinetx_preprocessed_manifest.json"
    metadata = json.loads(sidecar.read_text())
    write_json(
        sidecar,
        {
            **metadata,
            "database": str(alternate_db),
            "database_size_bytes": alternate_db.stat().st_size,
        },
    )
    parent_dir = root / "altered-source-parent"
    parent_dir.mkdir()
    parent, pins = prepare_parent(parent_dir, fixture_rows(), sidecar)
    rebound = config_for(root, alternate_db, sidecar, parent, pins)
    invalid_source = scenario(root, rebound, "bad-projection", "2026-01-01")
    cli(
        root,
        [
            "audit-mortality-source",
            "--config",
            invalid_source,
            "--output-dir",
            root / "rejected-audit",
            "--work-dir",
            root / "rejected-work",
        ],
        success=False,
        error="Raw patient death tokens differ from the canonical projection",
    )
    corrupted = root / "corrupted-copy"
    shutil.copytree(product, corrupted)
    parquet = next(corrupted.rglob("*.parquet"))
    original = parquet.read_bytes()
    parquet.write_bytes(original + b"tamper")
    with pytest.raises((ValueError, RuntimeError)):
        read_public(corrupted, trust, "FULL_DATA")
    parquet.write_bytes(original)
    # Pin the incompatible receipt itself, so rejection tests the version gate.
    receipt = json.loads(trust["receipt_path"].read_text())
    receipt["contract_version"] = "0.0"
    receipt_path = root / "unknown-version-receipt.json"
    write_json(receipt_path, receipt)
    with pytest.raises((ValueError, RuntimeError)):
        read_public(
            product,
            {
                **trust,
                "receipt_path": receipt_path,
                "expected_receipt_sha256": digest(receipt_path),
            },
            "FULL_DATA",
        )
    report = root / "stale-report.json"
    report.write_bytes(trust["validation_report_path"].read_bytes() + b" ")
    with pytest.raises((ValueError, RuntimeError)):
        read_public(product, {**trust, "validation_report_path": report}, "FULL_DATA")


def check_join(bundle, parent_trust, product, trust):
    import pandas as pd
    import pytest

    from trinetx_preprocessing.encounters.mortality import (
        join_mortality_v2,
        open_mortality_v2,
    )
    from trinetx_preprocessing.encounters.reader import read_encounters

    cols = [
        "patient_id",
        "encounter_id",
        "pat_enc_hash",
        "died",
        "death_date",
        "months_death_or_cens",
    ]
    for variant in VARIANTS:
        parent = read_encounters(bundle, variant=variant, columns=cols, **parent_trust)
        with open_mortality_v2(product, variant=variant, **trust) as reader:
            args = {
                "parent_variant": variant,
                "parent_manifest_sha256": digest(bundle / "manifest.json"),
                "columns": [PREFIX + "60d_lower"],
            }
            joined = join_mortality_v2(parent, reader, **args)
            pd.testing.assert_frame_equal(joined[cols], parent)
            values = joined.set_index("patient_id")[PREFIX + "60d_lower"]
            assert pd.isna(values.loc["missing"]) and values.loc["none"] == 0
            patients = pa.Table.from_batches(
                list(reader.iter_patient_batches())
            ).to_pylist()
            ids = [r["patient_id"] for r in patients]
            assert sorted(ids) == sorted({r["patient"] for r in fixture_rows()})
            with pytest.raises(ValueError):
                join_mortality_v2(parent, reader, **{**args, "parent_variant": "other"})
            with pytest.raises(ValueError):
                join_mortality_v2(
                    parent, reader, **{**args, "parent_manifest_sha256": "0" * 64}
                )
            with pytest.raises(ValueError):
                join_mortality_v2(parent.iloc[:-1], reader, **args)
            with pytest.raises(ValueError):
                join_mortality_v2(pd.concat([parent, parent.iloc[:1]]), reader, **args)
            extra = parent.iloc[:1].assign(
                patient_id="extra",
                encounter_id="unexpected",
                pat_enc_hash="extra-unexpected",
            )
            with pytest.raises(ValueError):
                join_mortality_v2(pd.concat([parent, extra]), reader, **args)


def check_audit(audit, rows):
    report = json.loads((audit / "audit_manifest.json").read_text())
    assert (
        report["source_evidence"]["raw_patient_lineage"]["status"]
        == "verified_raw_records"
    )
    with (audit / "fixed_denominator_scenarios.csv").open(newline="") as stream:
        scenarios = list(csv.DictReader(stream))
    for variant in VARIANTS:
        selected = selected_rows(rows, variant)
        assert (
            sum(
                r["dimension"] == "overall"
                and r["days"] == "60"
                and r["variant"] == variant
                for r in scenarios
            )
            == 2
        )
        for spec in scenarios:
            if (spec["variant"], spec["days"], spec["dimension"]) != (
                variant,
                "60",
                "overall",
            ):
                continue
            incl = [
                r
                for r in selected
                if r["lower"]
                or (
                    spec["scenario"] == "conflicts_uncertain"
                    and r["state"] == "chronology_conflict"
                )
            ]
            assert int(spec["denominator"]) == len(incl)
            assert (
                abs(
                    float(spec["legacy_mean"])
                    - sum(r["patient"] in {"feb", "indexmonth", "older"} for r in incl)
                    / len(incl)
                )
                < 1e-12
            )
            assert int(spec["encounters"]) == len(selected)
            assert int(spec["unique_patients"]) == len({r["patient"] for r in selected})
            assert (
                abs(
                    float(spec["risk_lower"])
                    - sum(int(r["lower"] or 0) for r in incl) / len(incl)
                )
                < 1e-12
            )
            assert (
                abs(
                    float(spec["risk_upper"])
                    - sum(int(r["upper"] or 1) for r in incl) / len(incl)
                )
                < 1e-12
            )


def check_captured_timing(audit, rows, *, complete):
    with (audit / "legacy_v2_reconciliation.csv").open(newline="") as stream:
        records = list(csv.DictReader(stream))
    for variant in VARIANTS:
        source = [
            row for row in records if row["days"] == "60" and row["variant"] == variant
        ]
        registry = [
            r
            for r in source
            if "REGISTRY" in json.loads(r["audit_raw_death_source"] or "[]")
        ]
        dual = [
            r
            for r in source
            if json.loads(r["audit_raw_death_source"] or "[]") == ["EHR", "REGISTRY"]
        ]
        assert sum(int(r["encounters"]) for r in dual) == 1
        # The raw-specific origin, the production death-source field, and EHR
        # clinical activity are separate. Numeric zero is a literal raw word.
        expected = [
            r
            for r in selected_rows(rows, variant)
            if r["months"] not in ("", "ABSENT", "NO_COLUMN")
        ]
        assert sum(int(r["encounters"]) for r in registry) == len(expected)
        assert sum(int(r["encounters"]) for r in registry if r["legacy"] == "1") == 3
        observed = sum(
            float(r["captured_uniform_events_ignoring_coverage"] or 0) for r in registry
        )
        assert (
            abs(
                observed - sum(expected_number(r["probability"]) or 0 for r in expected)
            )
            < 1e-12
        )
        if not complete:
            assert all(
                r["coverage"] == "unknown" and r["evaluable"] == "0" for r in source
            )


def verify(root, expected_hash=None):
    path = root / RECEIPT
    if expected_hash and digest(path) != expected_hash:
        raise ValueError("Mortality E2E receipt digest disagrees with caller pin")
    receipt = json.loads(path.read_text())
    if (
        receipt.get("schema") != "trinetx-mortality-e2e-v1"
        or receipt.get("status") != "passed"
        or receipt.get("exit_status") != 0
        or not receipt.get("legacy_unchanged")
    ):
        raise ValueError("Mortality E2E evidence does not describe a passing run")
    if (
        any(p.is_symlink() for p in root.rglob("*"))
        or inventory(root) != receipt["inventory"]
    ):
        raise ValueError("Mortality E2E inventory differs from the recorded run")
    for source in ("oracle.csv", "coverage.csv", "source_cases.csv"):
        if digest(root / "oracle" / source) != digest(FIXTURES / source):
            raise ValueError(
                "Recorded mortality expectations differ from the frozen oracle"
            )
    rows = fixture_rows()
    for variant in VARIANTS:
        pins = {
            "receipt_path": root / "validation-full" / "receipt.json",
            "validation_report_path": root / "validation-full" / "validation.json",
            "expected_receipt_sha256": receipt["inventory"][
                "validation-full/receipt.json"
            ]["sha256"],
        }
        check_oracle(
            read_public(root / "product-full", pins, variant),
            selected_rows(rows, variant),
        )
    check_audit(root / "audit", rows)
    check_captured_timing(root / "audit", rows, complete=True)
    return receipt


def main():
    import trinetx_preprocessing

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path)
    parser.add_argument("--require-installed", action="store_true")
    args = parser.parse_args()
    package = Path(trinetx_preprocessing.__file__).resolve()
    installed = (
        package.is_relative_to(Path(sys.prefix)) and "PYTHONPATH" not in os.environ
    )
    if args.require_installed and not installed:
        parser.error(
            "Run in a noneditable installed-wheel environment without PYTHONPATH"
        )
    root = args.artifact_dir.resolve()
    root.mkdir(parents=True, exist_ok=False)
    result = {
        "schema": "trinetx-mortality-e2e-v1",
        "command": sys.argv,
        "python": sys.version,
        "platform": platform.platform(),
        "package": str(package),
        "installed_noneditable": installed,
        "versions": {
            p: version(p)
            for p in ("trinetx-preprocessing", "duckdb", "pyarrow", "pandas")
        },
        "source": {
            p: digest(ROOT / p)
            for p in (
                "scripts/verify_mortality_v2_e2e.py",
                "scripts/verify_encounter_reader_e2e.py",
                "scripts/run_synthetic_example.py",
                "uv.lock",
                "pyproject.toml",
            )
        },
    }
    try:
        shutil.copytree(FIXTURES, root / "oracle")
        result.update(run(root), status="passed", exit_status=0)
    except Exception as exc:
        import traceback

        traceback.print_exc()
        result.update(
            status="failed", exit_status=1, error=f"{type(exc).__name__}: {exc}"
        )
    result["inventory"] = inventory(root)
    write_json(root / RECEIPT, result)
    print(
        json.dumps(
            {"receipt_sha256": digest(root / RECEIPT), "status": result["status"]}
        )
    )
    return result["exit_status"]


if __name__ == "__main__":
    raise SystemExit(main())
