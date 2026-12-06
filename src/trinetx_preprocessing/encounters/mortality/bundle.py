"""Build, validate or audit mortality companions from authenticated inputs."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ..builder import VARIANTS, ident, literal, sha256
from .artifacts import (
    KEYS,
    artifact_groups,
    check_manifest,
    contract,
    fields,
    file_record,
)
from .outcomes import HORIZONS, classify
from .source import stage_inputs
from .trust import (
    code_identity,
    destination,
    inputs,
    pinned_file,
    private_path,
    read_config,
    write_json,
)


def _check_empty(con, sql: str, label: str) -> None:
    if con.execute(f"SELECT EXISTS(SELECT 1 FROM ({sql}) LIMIT 1)").fetchone()[0]:
        raise ValueError(label)


def _same_rows(con, a: str, b: str, label: str) -> None:
    for left, right in ((a, b), (b, a)):
        _check_empty(con, f"({left}) EXCEPT ALL ({right})", label)


def _stage(con, views, config, binding):
    metadata = stage_inputs(con, views, config)
    coverage = binding["coverage"]
    classify(
        con,
        date.fromisoformat(coverage["admin_cutoff"])
        if coverage.get("admin_cutoff")
        else None,
        evidence_policy=config["evidence_policy"],
        min_reported_month=coverage.get("min_reported_month"),
        max_reported_month=coverage.get("max_reported_month"),
    )
    return metadata


def _check_population(con, views):
    expected = " UNION ALL ".join(
        f"SELECT {literal(variant)} variant, pat_enc_hash index_event_id, "
        f"patient_id, encounter_id, encounter_anchor_date index_date FROM {name}"
        for variant, name in views.items()
    )
    columns = ", ".join(KEYS)
    projection = (
        f"SELECT {columns}, mortality_v2_index_date AS index_date "
        "FROM mortality_encounters"
    )
    _same_rows(
        con,
        expected,
        projection,
        "Mortality population or anchor differs from its accepted parent",
    )
    _check_empty(
        con,
        "SELECT 1 FROM mortality_encounters WHERE variant IS NULL OR "
        "index_event_id IS NULL OR patient_id IS NULL OR encounter_id IS NULL",
        "Mortality encounter has a null original identifier",
    )
    for keys in ("variant, index_event_id", "variant, patient_id, encounter_id"):
        _check_empty(
            con,
            f"SELECT 1 FROM mortality_encounters GROUP BY {keys} HAVING count(*) <> 1",
            "Duplicate original mortality encounter key",
        )
    _same_rows(
        con,
        "SELECT patient_id FROM mortality_patients",
        "SELECT DISTINCT patient_id FROM mortality_encounters",
        "Mortality patient population differs from distinct encounter patients",
    )


def _select(kind, variant, bucket, partitions):
    table = "mortality_patients" if kind == "patient" else "mortality_encounters"
    conditions = [f"hash(patient_id) % {partitions} = {bucket}"]
    if variant:
        conditions.append(f"variant = {literal(variant)}")
    columns = ", ".join(ident(col) for col in fields(kind))
    order = (
        "patient_id"
        if kind == "patient"
        else "patient_id, encounter_id, index_event_id"
    )
    return (
        f"SELECT {columns} FROM {table} WHERE "
        + " AND ".join(conditions)
        + f" ORDER BY {order}"
    )


def build_mortality_v2(config_path: Path, output_dir: Path, work_dir: Path) -> dict:
    implementation = code_identity()
    config, pinned, protected = read_config(config_path)
    with destination(output_dir, work_dir, protected) as (out, scratch):
        with inputs(config, pinned, scratch) as (con, views, binding):
            source_evidence = _stage(con, views, config, binding)
            _check_population(con, views)
            inventory = {}
            for kind, variant, bucket, name in artifact_groups(config["partitions"]):
                query = _select(kind, variant, bucket, config["partitions"])
                con.execute(
                    f"COPY ({query}) TO {literal(out / name)} "
                    "(FORMAT PARQUET, COMPRESSION ZSTD)"
                )
                inventory[name] = file_record(out / name, kind)
            manifest = {
                **contract(),
                "status": "complete",
                "engineering_scope": "candidate",
                "bindings": binding,
                "evidence_policy": config["evidence_policy"],
                "partitions": config["partitions"],
                "source_evidence": source_evidence,
                "configuration_sha256": config["_configuration_sha256"],
                "implementation": implementation,
                "outputs": inventory,
            }
        if code_identity() != implementation:
            raise ValueError("Mortality producer identity changed during execution")
        write_json(out / "manifest.json", manifest)
    return manifest


def _check_values(con):
    for horizon in HORIZONS:
        p = f"mortality_v2_{horizon}d_"
        # Without a modeled outcome all four estimate fields must be missing together.
        endpoints = [p + x for x in ("lower", "upper", "prob_uniform", "midpoint")]
        lower, upper, prob, midpoint = endpoints
        clauses = ["mortality_v2_chronology_conflict AND " + lower + " IS NOT NULL"]
        clauses += [f"({lower} IS NULL) <> ({v} IS NULL)" for v in endpoints[1:]]
        clauses += [
            f"{lower} NOT IN (0,1)",
            f"{upper} NOT IN (0,1)",
            f"{midpoint} NOT IN (0,1)",
            f"NOT isfinite({prob})",
            f"{prob} NOT BETWEEN {lower} AND {upper}",
            f"{midpoint} NOT BETWEEN {lower} AND {upper}",
            f"{midpoint} <> CAST(({prob} >= 0.5) AS INTEGER)",
        ]
        _check_empty(
            con,
            "SELECT 1 FROM mortality_encounters WHERE " + " OR ".join(clauses),
            f"Incoherent modeled {horizon}-day mortality outcomes",
        )


def validate_mortality_v2(
    config_path: Path, bundle: Path, output_dir: Path, work_dir: Path
) -> dict:
    bundle = private_path(bundle)
    implementation = code_identity()
    config, pinned, protected = read_config(config_path)
    with destination(output_dir, work_dir, [*protected, bundle]) as (out, scratch):
        manifest_digest = sha256(bundle / "manifest.json")
        manifest = check_manifest(bundle)
        if manifest["implementation"] != implementation:
            raise ValueError(
                "Mortality validation requires the producing code and runtime"
            )
        with inputs(config, pinned, scratch) as (con, views, binding):
            if (
                binding != manifest["bindings"]
                or config["evidence_policy"] != manifest["evidence_policy"]
            ):
                raise ValueError(
                    "Mortality source, parent, coverage or evidence policy differs"
                )
            source_evidence = _stage(con, views, config, binding)
            if source_evidence != manifest["source_evidence"]:
                raise ValueError(
                    "Mortality source capabilities or lineage differ from the build"
                )
            _check_population(con, views)
            _check_values(con)
            counts = {"patients": 0, **{v: 0 for v in VARIANTS}}
            for kind, variant, bucket, name in artifact_groups(manifest["partitions"]):
                expected = _select(kind, variant, bucket, manifest["partitions"])
                actual = f"SELECT * FROM read_parquet({literal(bundle / name)})"
                _same_rows(
                    con,
                    expected,
                    actual,
                    f"Mortality product differs from bound inputs: {name}",
                )
                counts[variant or "patients"] += manifest["outputs"][name]["rows"]
        pinned_file(bundle / "manifest.json", manifest_digest)
        check_manifest(bundle)
        if code_identity() != implementation:
            raise ValueError("Mortality validator identity changed during execution")
        report = {
            **contract(),
            "pass": True,
            "scope": "engineering_only",
            "bundle_manifest_sha256": manifest_digest,
            "bindings": binding,
            "counts": counts,
            "validator": implementation,
            "checks": [
                "exact_patient_keys",
                "exact_variant_index_keys_and_dates",
                "all_fields_and_partitions",
                "endpoint_ranges_and_missingness",
                "source_parent_unchanged",
            ],
        }
        write_json(out / "validation.json", report)
        receipt = {
            **contract(),
            "scope": "engineering_only",
            "status": "validated",
            "bundle_manifest_sha256": manifest_digest,
            "validation_report_sha256": sha256(out / "validation.json"),
            "validated_implementation_sha256": implementation["package_code_sha256"],
            "bindings": binding,
            "counts": counts,
        }
        write_json(out / "receipt.json", receipt)
    return receipt


def audit_mortality_source(config_path: Path, output_dir: Path, work_dir: Path) -> dict:
    from .report import write_reconciliation

    implementation = code_identity()
    config, pinned, protected = read_config(config_path)
    with destination(output_dir, work_dir, protected) as (out, scratch):
        with inputs(config, pinned, scratch) as (con, views, binding):
            evidence = _stage(con, views, config, binding)
            _check_population(con, views)
            write_reconciliation(con, out)
            audit = {
                **contract(),
                "scope": "private_investigator_reconciliation",
                "bindings": binding,
                "source_evidence": evidence,
                "evidence_policy": config["evidence_policy"],
                "configuration_sha256": config["_configuration_sha256"],
                "implementation": implementation,
                "outputs": {
                    p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)}
                    for p in sorted(out.iterdir())
                    if p.is_file()
                },
            }
        if code_identity() != implementation:
            raise ValueError("Mortality audit identity changed during execution")
        write_json(out / "audit_manifest.json", audit)
    return audit
