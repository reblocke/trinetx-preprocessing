"""Encounter-level schema and immutable partition inventory for mortality v3."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ..acceptance import _sha256
from ..builder import VARIANTS, sha256
from ..return_acceptance import canonical_digest
from .artifacts import KEYS, TYPES
from .encoding_analysis import HORIZONS
from .report import _DAY_UNITS
from .trust import json_object, regular

KIND = "mortality_v3"
VERSION = "1.0"
CONVENTIONS = ("prior", "reported", "either")
PREFIX = "mortality_v3_"
EVIDENCE_SCHEMA = {
    "index_date": "DATE",
    "setting": "VARCHAR",
    "is_first_index": "BOOLEAN",
    "index_evidence": "VARCHAR",
    "index_verified": "BOOLEAN",
    "index_gas_modality": "VARCHAR",
    "record_state": "VARCHAR",
    "death_origin": "VARCHAR",
    "reported_month": "DATE",
    "birth_year": "INTEGER",
    "latest_gas": "DATE",
    "latest_acute": "DATE",
    "alive_through": "DATE",
    "prior_start": "DATE",
    "prior_lower": "DATE",
    "prior_end": "DATE",
    "reported_lower": "DATE",
    "reported_end": "DATE",
    "gas_days_in_reported_month": "BIGINT",
    "gas_days_after_reported_month": "BIGINT",
    "linked_gas_encounters_after_month": "BIGINT",
    "unlinked_gas_days_after_month": "BIGINT",
    "acute_encounters_after_month": "BIGINT",
}
STATE_FIELDS = {
    "state": "VARCHAR",
    "captured_lower": "TINYINT",
    "captured_upper": "TINYINT",
}
MODEL_FIELDS = {"prob_uniform": "DOUBLE", "prob_uniform_units": "BIGINT"}


def horizon_field(horizon: int, convention: str, field: str) -> str:
    """Name the primary combined endpoint or a convention-specific field."""
    if horizon not in HORIZONS or convention not in CONVENTIONS:
        raise ValueError("Unknown mortality horizon or month convention")
    if convention == "either":
        if field not in STATE_FIELDS:
            raise ValueError("The combined endpoint only has a state and two bounds")
        return f"{PREFIX}{horizon}d_{field.removeprefix('captured_')}"
    if field not in STATE_FIELDS and field not in MODEL_FIELDS:
        raise ValueError("Unknown convention-specific field")
    return f"{PREFIX}{horizon}d_{convention}_{field}"


SCHEMA = dict.fromkeys(KEYS, "VARCHAR")
SCHEMA.update({PREFIX + name: dtype for name, dtype in EVIDENCE_SCHEMA.items()})
for horizon in HORIZONS:
    for convention in CONVENTIONS:
        for name, dtype in STATE_FIELDS.items():
            SCHEMA[horizon_field(horizon, convention, name)] = dtype
        if convention != "either":
            for name, dtype in MODEL_FIELDS.items():
                SCHEMA[horizon_field(horizon, convention, name)] = dtype


def arrows() -> pa.Schema:
    return pa.schema([(name, TYPES[dtype]) for name, dtype in SCHEMA.items()])


def artifact_groups(partitions):
    for bucket in range(partitions):
        for variant in VARIANTS:
            yield variant, bucket, f"{variant.lower()}_{bucket:04d}.parquet"


def file_record(path: Path) -> dict:
    regular(path)
    parquet = pq.ParquetFile(path)
    if not parquet.schema_arrow.equals(arrows(), check_metadata=False):
        raise ValueError(
            f"Mortality v3 partition has an unexpected schema: {path.name}"
        )
    return {
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
        "rows": parquet.metadata.num_rows,
    }


def contract() -> dict:
    return {
        "kind": KIND,
        "contract_version": VERSION,
        "algorithm_version": VERSION,
        "schema_sha256": canonical_digest(list(SCHEMA.items())),
        "anchor": "qualifying_event",
        "horizons": list(HORIZONS),
        "variants": list(VARIANTS),
        "evidence_policy": "recorded_measured_pco2_and_verified_acute_start_v1",
        "primary_estimand": "either_month_captured_death_fixed_denominator_bounds",
        "conditional_model": "uniform_over_feasible_calendar_days_within_each_month",
        "probability_units_per_one": _DAY_UNITS,
    }


def check_manifest(bundle: Path) -> dict:
    manifest = json_object(bundle / "manifest.json")
    if any(manifest.get(key) != value for key, value in contract().items()):
        raise ValueError("Mortality v3 bundle contract or algorithm differs")
    if manifest.get("status") != "complete":
        raise ValueError("Incomplete mortality v3 product")
    _sha256(manifest.get("configuration_sha256"), "mortality v3 build configuration")
    implementation = manifest.get("implementation")
    if not isinstance(implementation, dict):
        raise ValueError("Mortality v3 bundle lacks its producer identity")
    _sha256(implementation.get("package_code_sha256"), "mortality v3 producer")
    runtime = implementation.get("runtime")
    if not isinstance(runtime, dict) or not all(
        isinstance(runtime.get(k), str) and runtime[k]
        for k in ("trinetx_preprocessing", "duckdb", "pandas", "pyarrow")
    ):
        raise ValueError("Mortality v3 producer runtime is incomplete")
    partitions = manifest.get("partitions")
    if type(partitions) is not int or not 1 <= partitions <= 1024:
        raise ValueError("Invalid mortality v3 partition count")
    names = {name for _, _, name in artifact_groups(partitions)}
    outputs = manifest.get("outputs")
    if not isinstance(outputs, dict) or set(outputs) != names:
        raise ValueError("Mortality v3 partition inventory differs from the contract")
    actual = {p.name for p in bundle.iterdir() if not p.name.startswith("._")}
    if actual != names | {"manifest.json"}:
        raise ValueError("Mortality v3 bundle contains missing or unlisted artifacts")
    for name in sorted(names):
        if outputs[name] != file_record(bundle / name):
            raise ValueError(f"Mortality v3 artifact differs from its manifest: {name}")
    return manifest
