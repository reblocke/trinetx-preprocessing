"""Validate physical mortality v3 rows against accepted indices and a pinned audit."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from ..builder import VARIANTS, ident, literal, sha256
from .bundle import _check_empty, _same_rows
from .encoding_analysis import (
    _KEYS,
    _event_gaps,
    _fixed_denominator_bounds,
    _residual_evidence,
    _window_summaries,
)
from .report import _DAY_UNITS, _partial, _pool
from .source import _patient_file_inventory
from .trust import (
    code_identity,
    destination,
    inputs,
    json_object,
    pinned_file,
    private_path,
    read_config,
    regular,
    write_json,
)
from .v3_artifacts import (
    CONVENTIONS,
    EVIDENCE_SCHEMA,
    HORIZONS,
    KEYS,
    PREFIX,
    check_manifest,
    contract,
    horizon_field,
)

CHECKS = (
    "authenticated_source_parent_and_raw_lineage_bindings",
    "original_variant_patient_encounter_index_and_anchor",
    "physical_variant_and_patient_partition",
    "first_index_in_accepted_variant",
    "source_states_and_calendar_intervals",
    "physical_60_and_90_day_states_bounds_and_probabilities",
    "pinned_encoding_coverage_gaps_days_residuals_windows_and_bounds",
)
AUDIT_TABLES = (*_KEYS, "encoding_bounds")


def _verify_audit(directory, digest):
    path = pinned_file(directory / "audit_manifest.json", digest)
    audit = json_object(path)
    names = {f"{table}.csv" for table in AUDIT_TABLES} | {"investigator_report.md"}
    if (
        audit.get("scope") != "private_mortality_encoding_comparison"
        or audit.get("audit_version") != "1.0"
        or set(audit.get("outputs", {})) != names
        or {p.name for p in directory.iterdir() if not p.name.startswith("._")}
        != names | {path.name}
    ):
        raise ValueError("Unexpected reference encoding audit or inventory")
    for name in names:
        expected = audit["outputs"][name]
        file = pinned_file(directory / name, expected["sha256"])
        if file.stat().st_size != expected["bytes"]:
            raise ValueError("Reference encoding audit output size differs")
    return audit


def _raw_patient_pins(con, config, audit):
    lineage = audit["source_evidence"]["raw_patient_lineage"]
    if lineage["status"] != "verified_raw_records":
        return {}
    root = config.get("raw_input_root")
    if root is None:
        raise ValueError("Authenticated raw patient origin is missing its source root")
    files = _patient_file_inventory(con)
    if [digest for _, digest, _, _ in files] != lineage["file_sha256"]:
        raise ValueError("Raw patient source inventory differs from encoding audit")
    pins = {}
    for relative, digest, _, _ in files:
        path = regular(root / relative)
        if not path.is_relative_to(root) or Path(relative).is_absolute():
            raise ValueError("Unsafe raw patient filename in canonical inventory")
        pins[pinned_file(path, digest)] = digest
    return pins


def _stage_parents(con, views, partitions):
    queries = [
        f"""SELECT {literal(variant)} AS variant, pat_enc_hash AS index_event_id,
                 patient_id, encounter_id, encounter_anchor_date AS index_date,
                 CASE encounter_type WHEN 1 THEN 'ambulatory' WHEN 2 THEN 'emergency'
                      WHEN 3 THEN 'inpatient' ELSE 'unknown' END AS setting
             FROM {ident(name)}"""
        for variant, name in views.items()
    ]
    con.execute(f"""
        CREATE TEMP TABLE v3_parent AS
        SELECT *, (hash(patient_id)%{partitions})::INTEGER AS bucket
        FROM ({" UNION ALL ".join(queries)}) ORDER BY bucket
    """)


def _stage_partition(con, bundle, partitions, bucket):
    # Read both physical files directly, preserving their known variant separately
    # from the variant stored on the rows.
    files = [
        f"SELECT *, {literal(variant)} AS file_variant FROM read_parquet("
        f"{literal(bundle / f'{variant.lower()}_{bucket:04d}.parquet')})"
        for variant in VARIANTS
    ]
    con.execute(
        "CREATE OR REPLACE TEMP TABLE v3_physical AS " + " UNION ALL ".join(files)
    )
    _check_empty(
        con,
        "SELECT 1 FROM v3_physical WHERE variant IS DISTINCT FROM file_variant "
        f"OR (hash(patient_id)%{partitions}) IS DISTINCT FROM {bucket} "
        "OR index_event_id IS NULL OR patient_id IS NULL OR encounter_id IS NULL",
        "Wrong physical partition, variant or missing original key in mortality v3",
    )
    cols = ", ".join(KEYS)
    _same_rows(
        con,
        f"SELECT {cols}, index_date, setting, row_number() OVER (PARTITION BY "
        "variant,patient_id ORDER BY index_date NULLS LAST,"
        " encounter_id,index_event_id)"
        f"=1 FROM v3_parent WHERE bucket={bucket}",
        f"SELECT {cols}, {PREFIX}index_date,{PREFIX}setting,{PREFIX}is_first_index "
        "FROM v3_physical",
        "Mortality v3 original keys, date, setting or first index differ from parent",
    )
    # Keep physical lower bounds under distinct names from the recomputed
    # supports produced by the historical audit classifier.
    renamed = {
        "prior_lower": "physical_prior_lower",
        "reported_lower": "physical_reported_lower",
        "gas_days_in_reported_month": "days_in_m",
        "gas_days_after_reported_month": "days_after_m",
        "linked_gas_encounters_after_month": "linked_after",
        "unlinked_gas_days_after_month": "unlinked_days_after",
        "acute_encounters_after_month": "acute_after",
    }
    evidence = ", ".join(
        f"{PREFIX}{field} AS {renamed.get(field, field)}" for field in EVIDENCE_SCHEMA
    )
    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW encoding_unit AS
        SELECT p.*, {evidence}, g.grain FROM v3_physical p,
            (VALUES ('encounter'),('patient')) g(grain)
        WHERE grain='encounter' OR {PREFIX}is_first_index
    """)


def _check_intervals(con):
    # All encounters for a person, including those shared across both variants,
    # describe the same source death and the same longitudinal clinical history.
    _check_empty(
        con,
        """SELECT 1 FROM encoding_unit WHERE grain='encounter' GROUP BY patient_id
           HAVING count(DISTINCT (record_state,death_origin,reported_month,birth_year,
                 latest_gas,latest_acute,days_in_m,days_after_m,linked_after,
                 unlinked_days_after,acute_after))<>1""",
        "Mortality v3 patient-level evidence differs across original indices",
    )
    _check_empty(
        con,
        """SELECT 1 FROM encoding_unit WHERE
            record_state IS NULL OR record_state NOT IN
                ('valid','source_unavailable','conflicting','mixed_valid_malformed',
                 'malformed','no_record')
            OR (reported_month IS NOT NULL) IS DISTINCT FROM (record_state='valid')
            OR day(reported_month)<>1
            OR death_origin IS NULL OR death_origin NOT IN
                ('EHR','Death Registry','Mixed','Other','Unavailable')
            OR days_in_m IS NULL OR days_in_m NOT BETWEEN 0 AND 31
            OR days_after_m IS NULL OR days_after_m<0
            OR linked_after IS NULL OR linked_after<0
            OR unlinked_days_after IS NULL
            OR unlinked_days_after NOT BETWEEN 0 AND days_after_m
            OR acute_after IS NULL OR acute_after<0
            OR prior_start IS DISTINCT FROM (reported_month-INTERVAL 1 MONTH)::DATE
            OR prior_end IS DISTINCT FROM reported_month-1
            OR reported_end IS DISTINCT FROM (reported_month+INTERVAL 1 MONTH)::DATE-1
            OR index_gas_modality IS NULL
            OR index_gas_modality NOT IN ('none','arterial','venous','both')
            OR index_verified IS NULL
            OR (index_verified AND (index_date IS NULL OR latest_acute IS NULL
                                   OR latest_acute<index_date))
            OR (index_gas_modality<>'none' AND (index_date IS NULL OR latest_gas IS NULL
                                                OR latest_gas<index_date))
            OR alive_through IS DISTINCT FROM greatest(latest_acute, latest_gas,
                CASE WHEN index_verified OR index_gas_modality<>'none'
                     THEN index_date END)
            OR physical_prior_lower IS DISTINCT FROM CASE WHEN record_state='valid'
                THEN greatest(prior_start,alive_through) END
            OR physical_reported_lower IS DISTINCT FROM CASE WHEN record_state='valid'
                THEN greatest(reported_month,alive_through) END
            OR index_evidence IS DISTINCT FROM CASE
                WHEN index_date IS NULL THEN 'missing_index'
                WHEN index_gas_modality<>'none' THEN 'gas_on_index'
                WHEN index_verified THEN 'verified_acute_index'
                WHEN latest_gas=index_date THEN 'same_day_patient_gas'
                WHEN alive_through>=index_date THEN 'other_care_on_or_after_index'
                ELSE 'unverified' END""",
        "Physical mortality v3 evidence or death interval is incoherent",
    )


def _check_window(con, horizon):
    # encoding_window contains independently recomputed windows from physical
    # interval endpoints, as well as the original stored per-row model fields.
    clauses = []
    for convention in CONVENTIONS:
        state = "union_state" if convention == "either" else f"{convention}_state"
        expressions = {
            "state": state,
            "captured_lower": f"({state}='definite')::TINYINT",
            "captured_upper": (
                f"({state} NOT IN ('outside','after','before','no_record'))::TINYINT"
            ),
        }
        if convention != "either":
            units = convention + "_units"
            expressions["prob_uniform_units"] = units
            expressions["prob_uniform"] = f"({units}/{_DAY_UNITS})"
        for key, expression in expressions.items():
            field = horizon_field(horizon, convention, key)
            clauses.append(f"{field} IS DISTINCT FROM {expression}")
    _check_empty(
        con,
        "SELECT 1 FROM encoding_window WHERE " + " OR ".join(clauses),
        f"Incorrect physical mortality v3 {horizon}-day state, bounds or probability",
    )


def _compare_csv(con, name, audit_dir):
    # The audit's CSV stores string strata that can look like years or months.
    # Supply exact column types instead of allowing CSV inference to coerce them.
    schema = [(c, t) for c, t, *_ in con.execute(f"DESCRIBE {name}").fetchall()]
    path = regular(audit_dir / f"{name}.csv")
    with path.open(newline="", encoding="utf-8") as stream:
        if next(csv.reader(stream), None) != [c for c, _ in schema]:
            raise ValueError(f"Reference table schema differs for {name}")
    columns = ", ".join(f"{literal(c)}:{literal(t)}" for c, t in schema)
    ref = f"read_csv({literal(path)}, columns={{{columns}}}, header=true)"
    _same_rows(
        con,
        f"SELECT * FROM {name}",
        f"SELECT * FROM {ref}",
        f"Physical mortality v3 rows differ from pinned audit table {name}",
    )


def _verify_rows(con, views, bundle, partitions, audit_dir):
    _stage_parents(con, views, partitions)
    for bucket in range(partitions):
        _stage_partition(con, bundle, partitions, bucket)
        _check_intervals(con)
        _partial(
            con,
            "encoding_coverage",
            """
            SELECT variant,grain,index_evidence,index_gas_modality,
                   record_state,death_origin,latest_gas IS NOT NULL AS has_gas,
                   latest_acute IS NOT NULL AS has_acute, count(*) AS units
            FROM encoding_unit GROUP BY ALL
            """,
            first=bucket == 0,
        )
        _event_gaps(con, bucket)
        _residual_evidence(con, bucket)
        for horizon in HORIZONS:
            _window_summaries(con, bucket, horizon)
            _check_window(con, horizon)
    for name, keys in _KEYS.items():
        probabilities = ("prior_prob_uniform_sum", "reported_prob_uniform_sum")
        _pool(
            con,
            name,
            keys,
            probabilities=probabilities if name == "encoding_windows" else (),
        )
    _fixed_denominator_bounds(con)
    for name in AUDIT_TABLES:
        _compare_csv(con, name, audit_dir)
    return dict(
        con.execute("SELECT variant, count(*) FROM v3_parent GROUP BY 1").fetchall()
    )


def _database_identity(path):
    stat = regular(path).stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def validate_mortality_v3(
    config_path: Path,
    bundle: Path,
    output_dir: Path,
    work_dir: Path,
    *,
    audit_dir: Path,
    expected_audit_manifest_sha256: str,
) -> dict:
    implementation = code_identity()
    bundle, audit_dir = private_path(bundle), private_path(audit_dir)
    config, pinned, protected = read_config(config_path)
    with destination(output_dir, work_dir, [*protected, bundle, audit_dir]) as (
        out,
        scratch,
    ):
        audit = _verify_audit(audit_dir, expected_audit_manifest_sha256)
        manifest_digest = sha256(regular(bundle / "manifest.json"))
        manifest = check_manifest(bundle)
        if (
            manifest["implementation"] != implementation
            or manifest["configuration_sha256"] != config["_configuration_sha256"]
            or manifest["bindings"] != audit.get("bindings")
            or manifest["source_evidence"] != audit.get("source_evidence")
        ):
            raise ValueError(
                "Mortality v3 build, audit source lineage, or configuration differs"
            )
        # The validation queries read only the accepted Parquet and audit files.
        # Hash the canonical database once and guard it through validation using
        # inode and OS change time, including modifications that restore the mtime.
        database = config["database"]
        identity = _database_identity(database)
        pinned_file(database, pinned.pop(database))
        print(
            "Mortality v3: validating physical encounter rows and audit aggregates",
            file=sys.stderr,
            flush=True,
        )
        with inputs(config, pinned, scratch) as (con, views, binding):
            if binding != manifest["bindings"]:
                raise ValueError(
                    "Mortality source or accepted parent differs from audit"
                )
            raw_pins = _raw_patient_pins(con, config, audit)
            counts = _verify_rows(con, views, bundle, manifest["partitions"], audit_dir)
            for path, digest in raw_pins.items():
                pinned_file(path, digest)
        if identity != _database_identity(database):
            raise ValueError(
                "Canonical database changed during mortality v3 validation"
            )
        pinned_file(bundle / "manifest.json", manifest_digest)
        check_manifest(bundle)
        _verify_audit(audit_dir, expected_audit_manifest_sha256)
        if implementation != code_identity():
            raise ValueError("Mortality v3 validator code changed during execution")
        common = {
            **contract(),
            "scope": "engineering_only",
            "bundle_manifest_sha256": manifest_digest,
            "audit_manifest_sha256": expected_audit_manifest_sha256,
            "bindings": binding,
            "counts": {variant: counts.get(variant, 0) for variant in VARIANTS},
        }
        report = {
            **common,
            "pass": True,
            "validator": implementation,
            "checks": list(CHECKS),
        }
        write_json(out / "validation.json", report)
        receipt = {
            **common,
            "status": "validated",
            "validation_report_sha256": sha256(out / "validation.json"),
            "validated_implementation_sha256": implementation["package_code_sha256"],
        }
        write_json(out / "receipt.json", receipt)
    return receipt
