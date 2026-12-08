#!/usr/bin/env python3
"""Verify paired-month mortality against independent keyed calendar cases."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import sys
import traceback
from datetime import date
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from verify_mortality_encoding_e2e import (
    FIXTURES as ENCODING_FIXTURES,
)
from verify_mortality_encoding_e2e import (
    PREFIX as PATIENT_PREFIX,
)
from verify_mortality_encoding_e2e import (
    inventory,
    prepare_encoding_source,
    require,
    synthetic_cases,
)
from verify_mortality_resource_e2e import read_csv
from verify_mortality_v2_e2e import (
    ROOT,
    VARIANTS,
    cli,
    config_for,
    digest,
    prepare_parent,
    scenario,
    write_json,
)

import trinetx_preprocessing

PREFIX = "mortality_v3_"
FIXTURES = ROOT / "tests/fixtures/mortality_v3"
RECEIPT = "mortality_v3_e2e.json"
DAY_UNITS = math.lcm(*range(1, 32))


def cases():
    rows = synthetic_cases()
    rows.append(
        dict(
            patient=PATIENT_PREFIX + "J",
            encounter="i",
            index="2022-02-01",
            months="202212",
            raw_origin="EHR",
            gas="",
            parent_setting=3,
        )
    )
    return rows


def oracle(variant):
    result = {}
    for r in read_csv(FIXTURES / "oracle.csv"):
        if (
            r["patient"] == "A"
            and r["encounter"] == "j"
            and variant == "AFTER_EXCLUSION"
        ):
            continue
        p = PATIENT_PREFIX + r["patient"]
        result[p, p + "_" + r["encounter"], int(r["horizon"])] = r
    return result


def validation_pins(root):
    return {
        "receipt_path": root / "validation/receipt.json",
        "expected_receipt_sha256": digest(root / "validation/receipt.json"),
        "validation_report_path": root / "validation/validation.json",
    }


def all_rows(batches):
    return [row for batch in batches for row in batch.to_pylist()]


def check_keyed_values(records, expected, variant):
    # Preserve the one source row per original key/variant; never join on a
    # reconstructed hash in production. These literal IDs are synthetic.
    by_key = {(r["patient_id"], r["encounter_id"]): r for r in records}
    require(len(by_key), len(records), "duplicate companion key")
    require(
        set(by_key),
        {(p, e) for p, e, _ in expected},
        (variant, "exact enrolled encounters"),
    )
    primaries = set()
    for (patient, enc, h), r in expected.items():
        row = by_key[patient, enc]
        require(row["variant"], variant, "embedded variant")
        require(row["index_event_id"], f"{patient}-{enc}", "original parent event key")
        primary = r["first_in_variant"] == "true"
        require(row[PREFIX + "is_first_index"], primary, "variant-specific first index")
        if primary:
            primaries.add((patient, enc))
        base = PREFIX + f"{h}d_"
        require(
            (row[base + "state"], row[base + "lower"], row[base + "upper"]),
            (r["either"], int(r["lower"]), int(r["upper"])),
            (variant, patient, enc, h, "combined bounds"),
        )
        for c in ("prior", "reported"):
            col = base + c + "_"
            s = r[c]
            require(row[col + "state"], s, (patient, enc, h, c, "state"))
            feasible = {
                "possible": (0, 1),
                "definite": (1, 1),
                "before": (0, 0),
                "after": (0, 0),
                "no_record": (0, 0),
            }
            want_bounds = feasible.get(s, (0, 1))
            require(
                (row[col + "captured_lower"], row[col + "captured_upper"]),
                want_bounds,
                (patient, h, c, "captured bounds"),
            )
            word = r[c + "_uniform"]
            fraction = Fraction(word) if word else None
            want = None if fraction is None else float(fraction)
            units = None if fraction is None else int(fraction * DAY_UNITS)
            require(
                row[col + "prob_uniform_units"],
                units,
                (patient, enc, h, c, "exact day weights"),
            )
            got = row[col + "prob_uniform"]
            if want is None:
                require(got, None, (patient, enc, h, c, "null probability"))
            elif got is None or not math.isclose(got, want, abs_tol=1e-14):
                raise ValueError(
                    f"{patient} {enc} {h}d {c}: expected {word}, observed {got}"
                )
        require(
            any(
                "prob" in k
                for k in row
                if k.startswith(base)
                and not k.startswith((base + "prior_", base + "reported_"))
            ),
            False,
            "unjustified mixing probability",
        )
    require(len(primaries), 14, (variant, "first-index patient count"))
    return primaries


def check_evidence(records):
    evidence = {r["patient_id"][len(PATIENT_PREFIX) :]: r for r in records}
    # These observations precede the outcome calculation. A's later captured gas
    # remains available in both variants even when its second index is excluded.
    wanted = {
        "A": ("EHR", "2024-03-01", "2024-03-01", 1, 0, 0, 0),
        "B": ("Death Registry", "2024-02-01", "2024-02-01", 1, 1, 1, 0),
        "C": ("Death Registry", "2022-04-01", "2022-04-01", 0, 4, 2, 1),
        "D": ("Mixed", None, "2022-11-30", 0, 0, 0, 0),
        "E": ("EHR", None, None, 0, 0, 0, 0),
        "F": ("EHR", None, "2022-02-28", 0, 0, 0, 0),
    }
    for p, (origin, gas, acute, in_month, after, linked, unlinked) in wanted.items():
        row = evidence[p]
        observed = tuple(
            row[PREFIX + k]
            for k in (
                "death_origin",
                "latest_gas",
                "latest_acute",
                "gas_days_in_reported_month",
                "gas_days_after_reported_month",
                "linked_gas_encounters_after_month",
                "unlinked_gas_days_after_month",
            )
        )
        require(
            observed,
            (
                origin,
                date.fromisoformat(gas) if gas else None,
                date.fromisoformat(acute) if acute else None,
                in_month,
                after,
                linked,
                unlinked,
            ),
            (p, "longitudinal source provenance"),
        )


def check_counts(output, records, variant):
    extra = int(variant == "FULL_DATA")
    for grain in ("patient", "encounter"):
        subset = [
            r for r in records if grain == "encounter" or r[PREFIX + "is_first_index"]
        ]
        add = extra if grain == "encounter" else 0
        for h, lower in ((60, 1), (90, 3)):
            shape = (
                len(subset),
                sum(r[PREFIX + f"{h}d_lower"] for r in subset),
                sum(r[PREFIX + f"{h}d_upper"] for r in subset),
            )
            want = (14 + add, lower + add, 12 + add)
            require(shape, want, (variant, grain, h, "independent hand counts"))
            prior = [
                r
                for r in output
                if (
                    r["variant"],
                    r["grain"],
                    r["horizon"],
                    r["dimension"],
                    r["stratum"],
                    r["convention"],
                )
                == (variant, grain, str(h), "overall", "all", "either_month")
            ]
            require(len(prior), 1, (variant, grain, h, "paired audit bound"))
            require(
                tuple(
                    int(prior[0][k])
                    for k in ("denominator", "lower_events", "upper_events")
                ),
                want,
                (variant, grain, h, "separately retained aggregate audit"),
            )


def must_refuse(action, label):
    try:
        action()
    except (ValueError, FileNotFoundError):
        return
    raise ValueError(f"Expected refusal: {label}")


def check_validation_revisions(root):
    from trinetx_preprocessing.encounters.mortality import open_mortality_v3

    report = json.loads((root / "validation/validation.json").read_text())
    receipt = json.loads((root / "validation/receipt.json").read_text())
    require(report.pop("validation_revision"), "2", "keyed validation report")
    require(receipt.pop("validation_revision"), "2", "keyed validation receipt")
    report["checks"].remove("patient_and_index_evidence_at_authenticated_original_keys")
    for name, legacy in (("original-validation", True), ("wrong-revision", False)):
        directory = root / name
        directory.mkdir()
        if not legacy:
            report["validation_revision"] = receipt["validation_revision"] = "2"
        report_path = directory / "validation.json"
        receipt_path = directory / "receipt.json"
        write_json(report_path, report)
        receipt["validation_report_sha256"] = digest(report_path)
        write_json(receipt_path, receipt)
        pins = {
            "receipt_path": receipt_path,
            "expected_receipt_sha256": digest(receipt_path),
            "validation_report_path": report_path,
        }
        if legacy:
            with open_mortality_v3(root / "product", variant="FULL_DATA", **pins):
                pass
        else:
            must_refuse(
                lambda: open_mortality_v3(
                    root / "product", variant="FULL_DATA", **pins
                ),
                "revision 2 receipt with original checks",
            )


def verify_rows(root, parent_trust, *, verify_join=True):
    from trinetx_preprocessing.encounters.mortality import (
        join_mortality_v3,
        open_mortality_v3,
    )
    from trinetx_preprocessing.encounters.reader import read_encounters

    bundle = root / "bundle"
    product = root / "product"
    audit_bounds = read_csv(root / "audit/encoding_bounds.csv")
    pins = validation_pins(root)
    for variant in VARIANTS:
        with open_mortality_v3(product, variant=variant, **pins) as reader:
            records = all_rows(reader.iter_batches(batch_size=3))
            expected = oracle(variant)
            primaries = check_keyed_values(records, expected, variant)
            primary_records = all_rows(reader.iter_patient_batches(batch_size=3))
            require(
                sorted((r["patient_id"], r["encounter_id"]) for r in primary_records),
                sorted(primaries),
                "reader primary subset",
            )
            check_evidence(records)
            check_counts(audit_bounds, records, variant)
            if not verify_join:
                continue
            columns = [
                "patient_id",
                "encounter_id",
                "pat_enc_hash",
                "died",
                "death_date",
                "months_death_or_cens",
            ]
            parent = (
                read_encounters(
                    bundle, variant=variant, columns=columns, **parent_trust
                )
                .iloc[::-1]
                .reset_index(drop=True)
            )
            args = dict(
                parent_variant=variant,
                parent_manifest_sha256=digest(bundle / "manifest.json"),
                columns=[
                    PREFIX + "60d_state",
                    PREFIX + "60d_lower",
                    PREFIX + "60d_upper",
                ],
            )
            joined = join_mortality_v3(parent, reader, **args)
            pd.testing.assert_frame_equal(joined[columns], parent)
            for row in joined.to_dict("records"):
                case = expected[row["patient_id"], row["encounter_id"], 60]
                require(
                    (
                        row[PREFIX + "60d_state"],
                        row[PREFIX + "60d_lower"],
                        row[PREFIX + "60d_upper"],
                    ),
                    (case["either"], int(case["lower"]), int(case["upper"])),
                    "join by original key",
                )
            must_refuse(
                lambda: join_mortality_v3(parent.iloc[:-1], reader, **args),
                "truncated parent",
            )
            must_refuse(
                lambda: join_mortality_v3(
                    parent, reader, **{**args, "parent_variant": "other"}
                ),
                "wrong variant",
            )
            must_refuse(
                lambda: join_mortality_v3(
                    parent, reader, **{**args, "parent_manifest_sha256": "0" * 64}
                ),
                "wrong parent",
            )
    must_refuse(
        lambda: open_mortality_v3(
            product,
            variant="FULL_DATA",
            **{**pins, "expected_receipt_sha256": "0" * 64},
        ),
        "stale receipt pin",
    )


def create_falsified_product(root, *, shift_primary=False):
    target = root / ("wrong-primary" if shift_primary else "corrupt-product")
    shutil.copytree(root / "product", target)
    m = json.loads((target / "manifest.json").read_text())
    # Rehash a syntactically sound mutation, so a refusal must inspect accepted
    # records or clinical values beyond the Parquet digest and field schema.
    for name, item in m["outputs"].items():
        if not name.endswith(".parquet"):
            continue
        path = target / name
        t = pq.read_table(path)
        keys = t.column_names
        col = PREFIX + ("is_first_index" if shift_primary else "60d_state")
        if col not in keys or t.num_rows == 0:
            continue
        ds = t[col].to_pylist()
        if shift_primary:
            family = [
                i
                for i, p in enumerate(t["patient_id"].to_pylist())
                if p == PATIENT_PREFIX + "A"
            ]
            if len(family) != 2:
                continue
            # Same patient and horizon states: merely counting first indices
            # would accept this exchange. The earlier original key must win.
            for i in family:
                ds[i] = not ds[i]
        else:
            ds[0] = "outside" if ds[0] != "outside" else "definite"
        field = t.schema.field(col)
        pq.write_table(
            t.set_column(keys.index(col), field, pa.array(ds, type=field.type)), path
        )
        item.update(bytes=path.stat().st_size, sha256=digest(path))
        write_json(target / "manifest.json", m)
        return target
    raise ValueError("No populated v3 Parquet partition to challenge")


def swap_patient_evidence(root):
    target = root / "swapped-patients"
    shutil.copytree(root / "product", target)
    manifest = json.loads((target / "manifest.json").read_text())
    for variant in VARIANTS:
        patients = {}
        for path in target.glob(f"{variant.lower()}_*.parquet"):
            table = pq.read_table(path)
            for index, row in enumerate(table.to_pylist()):
                patient = row["patient_id"].removeprefix(PATIENT_PREFIX)
                if patient in ("blank", "invalid"):
                    patients[patient] = path, index, row
        require(set(patients), {"blank", "invalid"}, "same-anchor swap fixtures")
        edits = {}
        for patient, other in (("blank", "invalid"), ("invalid", "blank")):
            path, index, row = patients[patient]
            donor = patients[other][2]
            require(
                tuple(
                    row[PREFIX + k] for k in ("index_date", "setting", "is_first_index")
                ),
                (date(2022, 3, 1), "emergency", True),
                "identical anchors, settings and patient membership",
            )
            require(
                row[PREFIX + "60d_state"],
                "no_record" if patient == "blank" else "unresolved",
                "distinct clinical outcomes before evidence exchange",
            )
            edits.setdefault(path, {})[index] = {
                key: value for key, value in donor.items() if key.startswith(PREFIX)
            }
        for path, changes in edits.items():
            table = pq.read_table(path)
            rows = table.to_pylist()
            for index, evidence in changes.items():
                rows[index].update(evidence)
            pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), path)
            manifest["outputs"][path.name].update(
                bytes=path.stat().st_size, sha256=digest(path)
            )
    write_json(target / "manifest.json", manifest)
    return target


def build(root):
    rows = cases()
    db, sidecar = prepare_encoding_source(root, rows)
    parent, trust = prepare_parent(root, rows, sidecar)
    cfg = config_for(root, db, sidecar, parent, trust)
    # Freeze caller-supplied trust pins along with the accepted synthetic parent.
    write_json(
        root / "parent-trust.json",
        {
            k: v.relative_to(root).as_posix() if isinstance(v, Path) else v
            for k, v in trust.items()
        },
    )
    cfgpath = scenario(root, cfg, "main", None)
    protected = (db.parent, parent, root / "raw-multiple-records", root / "canonical")
    initial = [inventory(path) for path in protected]

    def run(command, output, extra=(), config=cfgpath, success=True, error=None):
        cli(
            root,
            [
                command,
                "--config",
                config,
                "--output-dir",
                root / output,
                "--work-dir",
                root / ("work-" + output),
                *extra,
            ],
            success=success,
            error=error,
        )

    run("audit-mortality-encoding", "audit")
    audit_manifest = root / "audit/audit_manifest.json"

    def validate(product, label, ref=None, success=True, error=None):
        run(
            "validate-mortality-v3",
            label,
            [
                "--bundle",
                product,
                "--audit-dir",
                root / "audit",
                "--audit-manifest-sha256",
                ref or digest(audit_manifest),
            ],
            success=success,
            error=error,
        )

    ref_inventory = inventory(root / "audit")
    run("build-mortality-v3", "product")
    product = root / "product"
    validate(product, "validation")
    check_validation_revisions(root)
    verify_rows(root, trust)
    validate(product, "reject-audit-pin", "0" * 64, success=False)
    require(
        (root / "reject-audit-pin").exists(),
        False,
        "validation emitted for stale reference",
    )
    stale = scenario(
        root, {**cfg, "source_database_sha256": "0" * 64}, "stale-source", None
    )
    run("build-mortality-v3", "reject-source", config=stale, success=False)
    require((root / "reject-source").exists(), False, "build emitted for stale source")
    run("build-mortality-v3", "product", success=False)
    corrupted = create_falsified_product(root)
    from trinetx_preprocessing.encounters.mortality import open_mortality_v3

    must_refuse(
        lambda: open_mortality_v3(
            corrupted, variant="FULL_DATA", **validation_pins(root)
        ),
        "corrupt product read",
    )
    validate(
        corrupted,
        "reject-corrupt",
        success=False,
        error="Incorrect physical mortality v3 60-day",
    )
    require(
        (root / "reject-corrupt").exists(),
        False,
        "validation emitted for altered clinical outcome",
    )
    wrong_primary = create_falsified_product(root, shift_primary=True)
    validate(
        wrong_primary,
        "reject-primary",
        success=False,
        error="first index differ from parent",
    )
    require(
        (root / "reject-primary").exists(), False, "falsified primary index validated"
    )
    validate(
        swap_patient_evidence(root),
        "reject-swapped-patients",
        success=False,
        error="evidence differs from the authenticated source at original keys",
    )
    require(
        (root / "reject-swapped-patients").exists(),
        False,
        "validation emitted for exchanged patient evidence and outcomes",
    )
    require(
        [inventory(path) for path in protected],
        initial,
        "original inputs and accepted key universe",
    )
    require(
        inventory(root / "audit"), ref_inventory, "previously frozen aggregate audit"
    )
    return {
        "inputs_unchanged": True,
        "audit_manifest_sha256": digest(audit_manifest),
        "validation_receipt_sha256": digest(root / "validation/receipt.json"),
    }


def verify(root, expected_hash=None):
    path = root / RECEIPT
    if expected_hash is not None:
        require(digest(path), expected_hash, "E2E receipt pin")
    rec = json.loads(path.read_text())
    require(
        (rec["schema"], rec["status"], rec["exit_status"], rec["inputs_unchanged"]),
        ("trinetx-mortality-v3-e2e-v1", "passed", 0, True),
        "passing retained E2E evidence",
    )
    require(inventory(root, path), rec["files"], "retained synthetic inventory")
    require(
        inventory(root / "oracle"), inventory(FIXTURES), "independent v3 calendar cases"
    )
    require(
        inventory(root / "encoding-oracle"),
        inventory(ENCODING_FIXTURES),
        "independent paired chronology cases",
    )
    require(
        digest(root / "validation/receipt.json"),
        rec["validation_receipt_sha256"],
        "validated implementation and product",
    )
    require(
        digest(root / "audit/audit_manifest.json"),
        rec["audit_manifest_sha256"],
        "paired aggregate audit",
    )
    pins = json.loads((root / "parent-trust.json").read_text())
    for k in ("receipt_path", "validation_report_path"):
        pins[k] = root / pins[k]
    verify_rows(root, pins)
    return rec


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
    result = {
        "schema": "trinetx-mortality-v3-e2e-v1",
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
                "scripts/verify_mortality_v3_e2e.py",
                "scripts/verify_mortality_encoding_e2e.py",
                "scripts/verify_mortality_v2_e2e.py",
                "scripts/verify_mortality_resource_e2e.py",
                "scripts/verify_encounter_reader_e2e.py",
                "scripts/run_synthetic_example.py",
                "uv.lock",
                "pyproject.toml",
            )
        },
    }
    try:
        shutil.copytree(FIXTURES, root / "oracle")
        shutil.copytree(ENCODING_FIXTURES, root / "encoding-oracle")
        result.update(build(root), status="passed", exit_status=0)
    except Exception as exc:
        traceback.print_exc()
        result.update(
            status="failed", exit_status=1, error=f"{type(exc).__name__}: {exc}"
        )
    result["files"] = inventory(root, root / RECEIPT)
    write_json(root / RECEIPT, result)
    print(
        json.dumps(
            {"receipt_sha256": digest(root / RECEIPT), "status": result["status"]}
        )
    )
    return result["exit_status"]


if __name__ == "__main__":
    raise SystemExit(main())
