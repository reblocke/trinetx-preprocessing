"""Authenticated source staging for the private death-month encoding comparison."""

from __future__ import annotations

import csv
from pathlib import Path

from ..builder import ident, literal, sha256
from .bundle import _check_empty, _same_rows
from .outcomes import DEATH_RECORD_STATE, _stage_months
from .source import (
    _parents,
    _patient_file_inventory,
    _patient_lineage,
    _stage_encounter_dates,
    _stage_patient_records,
)
from .trust import code_identity, destination, inputs, read_config, write_json

GAS_ELEMENTS = ("source.arterial_pco2", "source.venous_pco2")


def _route(con, table, query, partitions):
    con.execute(f"""
        CREATE TEMP TABLE {table} AS
        SELECT *, (hash(patient_id) % {partitions})::INTEGER AS mortality_bucket
        FROM ({query}) ORDER BY mortality_bucket
    """)


def _append(con, name, query, bucket):
    command = f"INSERT INTO {name}" if bucket else f"CREATE TEMP TABLE {name} AS"
    con.execute(f"{command} {query}")


def _stage_gases(con, partitions):
    gas_list = ",".join(literal(e) for e in GAS_ELEMENTS)
    available = con.execute(
        "SELECT DISTINCT element_id FROM element_catalog "
        f"WHERE element_id IN ({gas_list})"
    ).fetchall()
    if {row[0] for row in available} != set(GAS_ELEMENTS):
        raise ValueError(
            "Source lacks a required specimen-specific PCO2 catalog element"
        )
    # Read the full catalog membership and laboratory projection once. Only the
    # two targeted membership sets participate in joins or sorting.
    con.execute(f"""
        CREATE TEMP TABLE encoding_gas_flags AS
        SELECT source_record_id,
               bool_or(element_id='source.arterial_pco2') AS arterial,
               bool_or(element_id='source.venous_pco2') AS venous
        FROM element_membership
        WHERE include IS TRUE AND element_id IN ({gas_list}) GROUP BY source_record_id
    """)
    _route(
        con,
        "encoding_gas_records",
        """
        WITH lab AS (
            SELECT l.patient_id, l.encounter_id, l.event_datetime::DATE AS day,
                   trim(l.date) AS raw_date, l.numeric_value, f.arterial, f.venous,
                   upper(trim(coalesce(l.derived_by_TriNetX,''))) AS derived
            FROM source_lab_measurement l
            JOIN encoding_gas_flags f USING(source_record_id)
            SEMI JOIN mortality_scope USING(patient_id)
        ), dated AS (
            SELECT *, CASE
                 WHEN regexp_full_match(raw_date, '[0-9]{8}')
                     THEN try_strptime(raw_date, '%Y%m%d')::DATE
                 WHEN regexp_full_match(raw_date, '[0-9]{14}')
                     THEN try_strptime(raw_date, '%Y%m%d%H%M%S')::DATE
                 WHEN regexp_full_match(raw_date, '[0-9]{4}-[0-9]{2}-[0-9]{2}([T ].+)?')
                     THEN try_cast(raw_date AS TIMESTAMP)::DATE END AS raw_day
            FROM lab
        )
        SELECT patient_id, encounter_id, day, arterial, venous,
               CASE WHEN numeric_value IS NULL OR NOT isfinite(numeric_value)
                        THEN 'nonnumeric_or_nonfinite'
                    WHEN raw_day IS NULL OR day IS NULL OR raw_day<>day
                        THEN 'absent_incomplete_or_discordant_day'
                    WHEN derived IN ('T','TRUE','1','YES','Y') THEN 'explicitly_derived'
                    WHEN derived NOT IN ('','F','FALSE','0','NO','N')
                        THEN 'unrecognized_derivation_flag'
                    ELSE 'measured' END AS evidence
        FROM dated
        """,
        partitions,
    )
    con.execute("DROP TABLE encoding_gas_flags")
    return dict(
        con.execute("""
            SELECT evidence, count(*) FROM encoding_gas_records GROUP BY evidence
        """).fetchall()
    )


def _birth_years(con, partitions):
    _route(
        con,
        "encoding_birth",
        """
        SELECT patient_id,
               CASE WHEN count(DISTINCT year_of_birth)=1
                       AND bool_and(coalesce(regexp_full_match(year_of_birth,'[0-9]{4}')
                                   AND year_of_birth<>'0000',false))
                    THEN try_cast(min(year_of_birth) AS INTEGER) END AS birth_year
        FROM source_patient SEMI JOIN mortality_scope USING(patient_id)
        GROUP BY patient_id
        """,
        partitions,
    )


def _source_capabilities(con):
    # Read header names, never values. Retain a distinction between a field
    # found in some file and one present across the domain.
    inventory = {}
    for domain, header in con.execute(
        "SELECT domain,header FROM source_file_inventory"
    ).fetchall():
        names = {name.strip().lower() for name in next(csv.reader([header]))}
        item = inventory.setdefault(domain, {"files": 0, "fields": {}})
        item["files"] += 1
        for name in sorted(names):
            if (
                "disposition" in name
                or "expired" in name
                or name
                in {
                    "date_of_death",
                    "death_date",
                    "hospital_expire_flag",
                    "discharge_status",
                    "patient_status_at_discharge",
                    "death_date_source_id",
                    "month_year_death",
                    "specimen_collection_date",
                    "collection_date",
                    "result_date",
                }
            ):
                item["fields"][name] = item["fields"].get(name, 0) + 1
    return inventory


def _stage_gas_slice(con, bucket):
    modality = """CASE WHEN bool_or(arterial) AND bool_or(venous) THEN 'both'
                       WHEN bool_or(arterial) THEN 'arterial' ELSE 'venous' END"""
    _append(
        con,
        "encoding_gas_encounters",
        f"""
        WITH gases AS (
           SELECT patient_id, encounter_id, day, {modality} AS gas_modality
           FROM encoding_gas_records
           WHERE mortality_bucket={bucket} AND evidence='measured'
           GROUP BY patient_id, encounter_id, day)
        SELECT g.*, a.encounter_id IS NOT NULL AS encounter_linked,
               {bucket}::INTEGER AS mortality_bucket
        FROM gases g LEFT JOIN encoding_encounter_dates a
          ON a.mortality_bucket={bucket} AND a.patient_id=g.patient_id
          AND a.encounter_id=g.encounter_id
        """,
        bucket,
    )
    _append(
        con,
        "encoding_gas_days",
        f"""
        SELECT patient_id, day,
             CASE WHEN bool_or(gas_modality IN ('both','arterial'))
                       AND bool_or(gas_modality IN ('both','venous')) THEN 'both'
                  WHEN bool_or(gas_modality='arterial') THEN 'arterial'
                  ELSE 'venous' END AS gas_modality,
             bool_or(encounter_linked) AS any_encounter_linked,
             bool_or(NOT encounter_linked) AS any_encounter_unlinked,
             {bucket}::INTEGER AS mortality_bucket
        FROM encoding_gas_encounters WHERE mortality_bucket={bucket}
        GROUP BY patient_id, day
        """,
        bucket,
    )


def _stage_patient_slice(con, coverage, bucket):
    con.execute(f"""CREATE OR REPLACE TEMP VIEW mortality_slice_death_records AS
        SELECT * FROM encoding_death_records WHERE mortality_bucket={bucket}""")
    _stage_months(
        con, coverage.get("min_reported_month"), coverage.get("max_reported_month")
    )
    _append(
        con,
        "encoding_patients",
        f"""
        WITH patients AS (
            SELECT DISTINCT patient_id FROM encoding_parent
            WHERE mortality_bucket={bucket}
        ), classified AS (
            SELECT p.patient_id, m.sole_month,
                   {DEATH_RECORD_STATE} AS death_record_state
            FROM patients p LEFT JOIN mortality_months m USING(patient_id)
        ), labels AS (
            SELECT DISTINCT p.patient_id,
                   CASE WHEN coalesce(trim(o.raw_origin),'')='' THEN 'Unavailable'
                        WHEN upper(trim(o.raw_origin)) IN ('REGISTRY','DEATH REGISTRY')
                            THEN 'Death Registry'
                        WHEN upper(trim(o.raw_origin))='EHR' THEN 'EHR'
                        ELSE 'Other' END AS label
            FROM classified p JOIN encoding_origins o USING (patient_id)
            WHERE o.mortality_bucket={bucket} AND p.death_record_state='valid'
                  AND strftime(p.sole_month,'%Y%m')=o.raw_month
        ), origins AS (
            SELECT patient_id, CASE WHEN count(*) FILTER(WHERE label<>'Unavailable')>1
                   THEN 'Mixed' WHEN bool_or(label='Unavailable') THEN 'Unavailable'
                   ELSE min(label) END
                   AS death_origin FROM labels GROUP BY patient_id
        )
        SELECT p.patient_id, p.death_record_state,
               CASE WHEN p.death_record_state='valid' THEN p.sole_month END
                   AS reported_month,
               coalesce(o.death_origin,'Unavailable') AS death_origin,
               b.birth_year, {bucket}::INTEGER AS mortality_bucket
        FROM classified p LEFT JOIN origins o USING(patient_id)
        LEFT JOIN encoding_birth b ON b.patient_id=p.patient_id
            AND b.mortality_bucket={bucket}
        """,
        bucket,
    )


def _stage_index_slice(con, bucket):
    _append(
        con,
        "encoding_indices",
        f"""
        SELECT k.*, coalesce(k.index_date=e.verified_day,false) AS index_verified,
               coalesce(g.gas_modality,'none') AS index_gas_modality
        FROM encoding_parent k LEFT JOIN encoding_encounter_dates e
          ON e.patient_id=k.patient_id AND e.encounter_id=k.encounter_id
              AND e.mortality_bucket={bucket}
        LEFT JOIN encoding_gas_encounters g ON g.patient_id=k.patient_id
          AND g.encounter_id=k.encounter_id AND g.day=k.index_date
          AND g.mortality_bucket={bucket}
        WHERE k.mortality_bucket={bucket}
        """,
        bucket,
    )


def _validate_population(con, views, partitions):
    # Independently compare the two accepted projections' original keys and
    # dates after staging. Bucket the global index-key uniqueness separately.
    source = " UNION ALL ".join(
        f"SELECT {literal(variant)} AS variant, pat_enc_hash AS index_event_id, "
        "patient_id, encounter_id, encounter_anchor_date AS index_date "
        f"FROM {ident(view)}"
        for variant, view in views.items()
    )
    _route(con, "encoding_expected", source, partitions)
    con.execute(f"""
        CREATE TEMP TABLE encoding_key_check AS
        SELECT variant, index_event_id,
               (hash(index_event_id)%{partitions})::INTEGER AS bucket
        FROM encoding_indices ORDER BY bucket
    """)
    _check_empty(
        con,
        "SELECT 1 FROM encoding_indices WHERE index_event_id IS NULL "
        "OR encounter_id IS NULL OR patient_id IS NULL",
        "Missing accepted original key in encoding audit",
    )
    cols = "variant,index_event_id,patient_id,encounter_id,index_date"
    for bucket in range(partitions):
        where = f"WHERE mortality_bucket={bucket}"
        _same_rows(
            con,
            f"SELECT {cols} FROM encoding_expected {where}",
            f"SELECT {cols} FROM encoding_indices {where}",
            "Encoding audit differs from original accepted encounters",
        )
        _same_rows(
            con,
            f"SELECT DISTINCT patient_id FROM encoding_expected {where}",
            f"SELECT patient_id FROM encoding_patients {where}",
            "Encoding audit differs from original distinct patients",
        )
        _check_empty(
            con,
            f"SELECT 1 FROM encoding_key_check WHERE bucket={bucket} "
            "GROUP BY variant,index_event_id HAVING count(*)<>1",
            "Duplicate original index key in encoding audit",
        )
        _check_empty(
            con,
            f"SELECT 1 FROM encoding_indices {where} "
            "GROUP BY variant,patient_id,encounter_id "
            "HAVING count(*)<>1",
            "Duplicate original encounter key in encoding audit",
        )


def stage_encoding_inputs(con, views, config, binding):
    """Prepare private date evidence without producing or updating outcome labels."""
    partitions = config["partitions"]
    if type(partitions) is not int or not 1 <= partitions <= 1024:
        raise ValueError("Invalid encoding diagnostic partition count")
    _parents(con, views)
    _route(con, "encoding_parent", "SELECT * FROM mortality_parent_keys", partitions)
    files = _patient_file_inventory(con)
    _stage_patient_records(con, files)
    lineage = _patient_lineage(
        con, config.get("raw_input_root"), files, death_token_origins=True
    )
    _route(con, "encoding_origins", "SELECT * FROM mortality_token_origins", partitions)
    _route(
        con,
        "encoding_death_records",
        "SELECT * FROM mortality_death_records",
        partitions,
    )
    _birth_years(con, partitions)
    _stage_encounter_dates(con)
    _route(
        con,
        "encoding_encounter_dates",
        "SELECT patient_id,encounter_id,verified_day FROM mortality_encounter_dates",
        partitions,
    )
    con.execute("""
        CREATE TEMP VIEW encoding_acute_days AS SELECT patient_id,encounter_id,
               verified_day AS day,mortality_bucket FROM encoding_encounter_dates
        WHERE verified_day IS NOT NULL
    """)
    gas_counts = _stage_gases(con, partitions)
    for bucket in range(partitions):
        _stage_gas_slice(con, bucket)
        _stage_patient_slice(con, binding["coverage"], bucket)
        _stage_index_slice(con, bucket)
    _validate_population(con, views, partitions)
    return {
        "raw_patient_lineage": lineage,
        "death_origin_basis": "authenticated raw origin for the valid token",
        "blood_gas_catalog_elements": list(GAS_ELEMENTS),
        "blood_gas_candidate_records": gas_counts,
        "gas_day_definition": "finite numeric specimen-specific PCO2 with source day "
        "matching canonical date, no affirmative or unrecognized derivation flag",
        "index_gas_linkage": "identical original patient, encounter, and day",
        "independent_acute_start": "nonderived HCO inpatient or emergency start",
        "source_fields": _source_capabilities(con),
    }


def audit_mortality_encoding(
    config_path: Path, output_dir: Path, work_dir: Path
) -> dict:
    """Publish a private aggregate comparison after authenticating its inputs."""
    from .encoding_analysis import write_encoding_comparison
    from .encoding_report import generate_report

    implementation = code_identity()
    config, pinned, protected = read_config(config_path)
    with destination(output_dir, work_dir, protected) as (out, scratch):
        with inputs(config, pinned, scratch) as (con, views, binding):
            evidence = stage_encoding_inputs(con, views, config, binding)
            write_encoding_comparison(con, out, partitions=config["partitions"])
            generate_report(out)
            audit = {
                "scope": "private_mortality_encoding_comparison",
                "audit_version": "1.0",
                "scientific_status": "investigator_review_pending",
                "bindings": binding,
                "source_evidence": evidence,
                "configuration_sha256": config["_configuration_sha256"],
                "implementation": implementation,
                "resources": {
                    "patient_partitions": config["partitions"],
                    "memory_limit_mib": config["memory_limit_mib"],
                    "effective_duckdb_memory_limit": con.execute(
                        "SELECT current_setting('memory_limit')"
                    ).fetchone()[0],
                    "effective_duckdb_threads": con.execute(
                        "SELECT current_setting('threads')"
                    ).fetchone()[0],
                },
                "outputs": {
                    p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)}
                    for p in sorted(out.iterdir())
                    if p.is_file()
                },
            }
        if code_identity() != implementation:
            raise ValueError("Mortality audit code changed during execution")
        write_json(out / "audit_manifest.json", audit)
    return audit
