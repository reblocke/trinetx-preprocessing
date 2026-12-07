"""Build the original-key mortality v3 companion from authenticated inputs."""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb

from ..builder import ident, literal
from .encoding_analysis import stage_comparison_units, stage_window_states
from .encoding_source import stage_encoding_inputs
from .report import _DAY_UNITS
from .trust import code_identity, destination, inputs, read_config, write_json
from .v3_artifacts import (
    CONVENTIONS,
    EVIDENCE_SCHEMA,
    HORIZONS,
    KEYS,
    PREFIX,
    SCHEMA,
    artifact_groups,
    contract,
    file_record,
    horizon_field,
)

# Keep contradictory bounds visible. Without a valid source interval the latest
# clinical observation is evidence of survival alone and cannot date a death.
_EVIDENCE_EXPRESSIONS = {
    "is_first_index": "patient_index=1",
    "prior_lower": "CASE WHEN record_state='valid' THEN prior_lower END",
    "reported_lower": "CASE WHEN record_state='valid' THEN reported_lower END",
    "gas_days_in_reported_month": "days_in_m",
    "gas_days_after_reported_month": "days_after_m",
    "linked_gas_encounters_after_month": "linked_after",
    "unlinked_gas_days_after_month": "unlinked_days_after",
    "acute_encounters_after_month": "acute_after",
}


def _horizon_projection(horizon: int) -> list[str]:
    fields = []
    for convention in CONVENTIONS:
        state = "union_state" if convention == "either" else f"{convention}_state"
        expressions = {
            "state": state,
            "captured_lower": f"({state}='definite')",
            "captured_upper": (
                f"({state} NOT IN ('before','after','outside','no_record'))"
            ),
        }
        if convention != "either":
            units = f"{convention}_units"
            expressions.update(
                prob_uniform=f"({units}/{_DAY_UNITS})",
                prob_uniform_units=units,
            )
        for field, expression in expressions.items():
            name = horizon_field(horizon, convention, field)
            fields.append(f"CAST(({expression}) AS {SCHEMA[name]}) AS {ident(name)}")
    return fields


def stage_v3_bucket(con: duckdb.DuckDBPyConnection, bucket: int) -> None:
    """Materialize both horizons for each accepted encounter in one patient bucket."""
    stage_comparison_units(con, bucket, encounter_rows_only=True)
    keys = ", ".join(KEYS)
    # The diagnostic's classifier is evaluated once per horizon. Preserve the
    # first horizon's projection before replacing the temporary window table.
    for days in HORIZONS:
        stage_window_states(con, days)
        fields = _horizon_projection(days)
        if days == HORIZONS[0]:
            for suffix, dtype in EVIDENCE_SCHEMA.items():
                expression = _EVIDENCE_EXPRESSIONS.get(suffix, suffix)
                fields.append(
                    f"CAST(({expression}) AS {dtype}) AS {ident(PREFIX + suffix)}"
                )
        projection = ", ".join(fields)
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE v3_window_{days} AS "
            f"SELECT {keys},{projection} FROM encoding_window"
        )
    con.execute(
        "CREATE OR REPLACE TEMP VIEW v3_encounters AS "
        f"SELECT {', '.join(ident(col) for col in SCHEMA)} "
        f"FROM v3_window_60 JOIN v3_window_90 USING ({keys})"
    )


def build_mortality_v3(config_path: Path, output_dir: Path, work_dir: Path) -> dict:
    """Publish a new private bundle with strict parent, source and schema bindings."""
    implementation = code_identity()
    config, pinned, protected = read_config(config_path)
    partitions = config["partitions"]
    with destination(output_dir, work_dir, protected) as (out, scratch):
        with inputs(config, pinned, scratch) as (con, views, binding):
            print(
                "Mortality v3: staging authenticated source evidence",
                file=sys.stderr,
                flush=True,
            )
            source_evidence = stage_encoding_inputs(con, views, config, binding)
            print(
                "Mortality v3: writing original-key encounter partitions",
                file=sys.stderr,
                flush=True,
            )
            inventory = {}
            current_bucket = None
            for variant, bucket, name in artifact_groups(partitions):
                if bucket != current_bucket:
                    stage_v3_bucket(con, bucket)
                    current_bucket = bucket
                    if bucket % 16 == 0:
                        print(
                            f"Mortality v3: partition {bucket + 1}/{partitions}",
                            file=sys.stderr,
                            flush=True,
                        )
                con.execute(
                    "COPY (SELECT * FROM v3_encounters "
                    f"WHERE variant={literal(variant)} "
                    "ORDER BY patient_id,encounter_id,index_event_id) "
                    f"TO {literal(out / name)} (FORMAT PARQUET, COMPRESSION ZSTD)"
                )
                inventory[name] = file_record(out / name)
            manifest = {
                **contract(),
                "status": "complete",
                "engineering_scope": "candidate",
                "bindings": binding,
                "partitions": partitions,
                "resources": {
                    "patient_partitions": partitions,
                    "memory_limit_mib": config["memory_limit_mib"],
                    "effective_duckdb_memory_limit": con.execute(
                        "SELECT current_setting('memory_limit')"
                    ).fetchone()[0],
                    "effective_duckdb_threads": con.execute(
                        "SELECT current_setting('threads')"
                    ).fetchone()[0],
                },
                "source_evidence": source_evidence,
                "configuration_sha256": config["_configuration_sha256"],
                "implementation": implementation,
                "outputs": inventory,
            }
        if code_identity() != implementation:
            raise ValueError("Mortality v3 producer identity changed during execution")
        write_json(out / "manifest.json", manifest)
    return manifest
