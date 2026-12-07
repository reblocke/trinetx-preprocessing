"""Mortality v2 schema, partition inventory, and authenticated disk checks."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ..acceptance import _sha256
from ..builder import VARIANTS, sha256
from ..return_acceptance import canonical_digest
from .outcomes import ENCOUNTER_SCHEMA, HORIZONS, PATIENT_SCHEMA, POLICIES
from .trust import json_object, regular

KIND = "mortality_v2"
VERSION = "1.0"
KEYS = ("variant", "index_event_id", "patient_id", "encounter_id")
TYPES = {
    "VARCHAR": pa.string(),
    "DATE": pa.date32(),
    "BOOLEAN": pa.bool_(),
    "BIGINT": pa.int64(),
    "INTEGER": pa.int32(),
    "TINYINT": pa.int8(),
    "DOUBLE": pa.float64(),
}


def fields(kind):
    return PATIENT_SCHEMA if kind == "patient" else ENCOUNTER_SCHEMA


def arrows(kind):
    return pa.schema([(name, TYPES[t]) for name, t in fields(kind).items()])


def artifact_groups(partitions):
    for bucket in range(partitions):
        yield "patient", None, bucket, f"patients_{bucket:04d}.parquet"
        for variant in VARIANTS:
            yield (
                "encounter",
                variant,
                bucket,
                f"{variant.lower()}_{bucket:04d}.parquet",
            )


def file_record(path: Path, kind: str) -> dict:
    regular(path)
    parquet = pq.ParquetFile(path)
    if not parquet.schema_arrow.equals(arrows(kind), check_metadata=False):
        raise ValueError(
            f"Mortality schema differs from its frozen contract: {path.name}"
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
        "schema_sha256": canonical_digest(
            {s: list(fields(s).items()) for s in ("patient", "encounter")}
        ),
        "anchor": "qualifying_event",
        "horizons": list(HORIZONS),
        "variants": list(VARIANTS),
    }


def check_manifest(bundle: Path) -> dict:
    manifest = json_object(bundle / "manifest.json")
    if any(manifest.get(k) != v for k, v in contract().items()):
        raise ValueError(
            "Mortality artifact has an unsupported product, schema or algorithm"
        )
    if (
        manifest.get("status") != "complete"
        or manifest.get("evidence_policy") not in POLICIES
    ):
        raise ValueError("Incomplete mortality product or unsupported evidence policy")
    _sha256(manifest.get("configuration_sha256"), "mortality build configuration")
    implementation = manifest.get("implementation")
    if not isinstance(implementation, dict):
        raise ValueError("Mortality bundle lacks its producer identity")
    _sha256(implementation.get("package_code_sha256"), "producer package")
    runtime = implementation.get("runtime")
    if not isinstance(runtime, dict) or not all(
        isinstance(runtime.get(k), str) and runtime[k]
        for k in ("trinetx_preprocessing", "duckdb", "pandas", "pyarrow")
    ):
        raise ValueError("Mortality producer runtime is incomplete")
    partitions = manifest.get("partitions")
    if type(partitions) is not int or not 1 <= partitions <= 1024:
        raise ValueError("Invalid mortality partition count")
    names = {name for _, _, _, name in artifact_groups(partitions)}
    outputs = manifest.get("outputs")
    if not isinstance(outputs, dict) or set(outputs) != names:
        raise ValueError(
            "Mortality artifact inventory is incomplete or has extra files"
        )
    actual = {p.name for p in bundle.iterdir() if not p.name.startswith("._")}
    if actual != names | {"manifest.json"}:
        raise ValueError("Mortality bundle contains missing or unlisted artifacts")
    for kind, _, _, name in artifact_groups(partitions):
        if outputs[name] != file_record(bundle / name, kind):
            raise ValueError(f"Mortality artifact differs from its manifest: {name}")
    return manifest
