"""Bounded source projections and lineage diagnostics for mortality v2."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ..builder import VARIANTS, ident, literal
from ..compatibility import digest, file_identity, no_symlinks, validate_companion
from ..returns_v2 import ACUTE_TYPES

NEGATIVE_FLAGS = "('F','FALSE','0','NO','N')"


def _raw_calendar_day(raw: str, *, encounter_start: bool = False) -> str:
    """Parse a complete captured calendar day, including compact timestamps."""
    if encounter_start:
        # Require a complete date prefix. The timestamp cast validates the
        # whole field, including a time on the next line of a quoted CSV cell.
        date_prefix = "^[0-9]{4}[^0-9][0-9]{1,2}[^0-9][0-9]{1,2}"
        separated_day_check = f"regexp_matches({raw}, '{date_prefix}')"
    else:
        gas_date = "[0-9]{4}-[0-9]{2}-[0-9]{2}([T ].+)?"
        separated_day_check = f"regexp_full_match({raw}, '{gas_date}')"
    return f"""CASE
        WHEN regexp_full_match({raw}, '[0-9]{{8}}')
            THEN try_strptime({raw}, '%Y%m%d')::DATE
        WHEN regexp_full_match({raw}, '[0-9]{{14}}')
            THEN try_strptime({raw}, '%Y%m%d%H%M%S')::DATE
        WHEN {separated_day_check}
            THEN try_cast({raw} AS TIMESTAMP)::DATE END"""


def _parents(con, views):
    if set(views) != set(VARIANTS):
        raise ValueError("Mortality needs both independently accepted variants")
    queries = []
    for variant, name in views.items():
        queries.append(f"""
            SELECT {literal(variant)} AS variant, pat_enc_hash AS index_event_id,
                patient_id, encounter_id, encounter_anchor_date AS index_date,
                CASE encounter_type WHEN 1 THEN 'ambulatory' WHEN 2 THEN 'emergency'
                     WHEN 3 THEN 'inpatient' ELSE 'unknown' END AS setting,
                death_date IS NOT NULL AS legacy_record_present,
                CASE WHEN death_date IS NOT NULL THEN encounter_anchor_date
                     + CAST(death_date AS INTEGER)
                     END AS legacy_death_date
            FROM {ident(name)}
        """)
    con.execute(
        "CREATE TEMP TABLE mortality_parent_keys AS " + " UNION ALL ".join(queries)
    )
    con.execute("""
        CREATE TEMP TABLE mortality_scope AS
        SELECT DISTINCT patient_id FROM mortality_parent_keys
    """)


def _stage_encounter_dates(con):
    # The clinical date must agree with its captured source text. Network/HCO
    # origin alone does not establish contemporaneity or an organization's ID.
    con.execute(f"""
        CREATE TEMP TABLE mortality_encounter_dates AS
        WITH evidence AS (
            SELECT s.patient_id, s.encounter_id, start_datetime::DATE AS day,
                   upper(trim(type)) IN {ACUTE_TYPES} AND
                   upper(trim(source_id))='HCO' AND
                   upper(trim(derived_by_TriNetX)) IN {NEGATIVE_FLAGS} AND
                   upper(trim(start_date_derived_by_TriNetX)) IN {NEGATIVE_FLAGS} AND
                   start_timestamp_precision IN ('date_only','timestamp') AND
                   {_raw_calendar_day("trim(start_date)", encounter_start=True)}
                       = start_datetime::DATE AS observed
            FROM source_encounter s SEMI JOIN mortality_scope USING(patient_id)
            WHERE s.encounter_id IS NOT NULL
        )
        SELECT patient_id, encounter_id, max(day) AS last_candidate,
               CASE WHEN count(DISTINCT day) FILTER (WHERE observed)=1
                    THEN min(day) FILTER (WHERE observed) END AS verified_day
        FROM evidence GROUP BY patient_id, encounter_id
    """)


def _stage_encounters(con):
    _stage_encounter_dates(con)
    con.execute("""
        CREATE TEMP TABLE mortality_indices AS
        SELECT k.*, coalesce(k.index_date=e.verified_day, false) AS index_verified,
               NULL::VARCHAR AS gas_modality, NULL::VARCHAR AS co2_category
        FROM mortality_parent_keys k LEFT JOIN mortality_encounter_dates e
        USING(patient_id,encounter_id)
    """)
    # Each genuine, distinct later encounter is retained once. Anchors used
    # to authenticate index dates are accounted for separately by the classifier.
    con.execute("""
        CREATE TEMP TABLE mortality_activity AS
        SELECT e.patient_id, verified_day AS event_date,
               'observed_encounter_start' AS domain,
               true AS credible
        FROM mortality_encounter_dates e
        WHERE verified_day IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM mortality_indices i WHERE i.patient_id=e.patient_id
            AND i.encounter_id=e.encounter_id AND i.index_verified
            AND i.index_date=e.verified_day)
        UNION ALL
        SELECT patient_id, max(last_candidate), 'encounter_start', false
        FROM mortality_encounter_dates WHERE last_candidate IS NOT NULL
        GROUP BY patient_id
    """)
    # Maxima suffice for candidate contradictions and are never used to
    # constrain a death interval. The flow lacks source/derivation flags.
    for table, column, domain in (
        ("source_encounter_flow", "start_datetime", "encounter_flow"),
        ("source_lab_measurement", "event_datetime", "lab_result_recorded"),
        ("source_vital_measurement", "event_datetime", "vital_recorded"),
    ):
        con.execute(
            f"""
            INSERT INTO mortality_activity
            SELECT patient_id, max({column})::DATE, ?, false FROM {table}
            SEMI JOIN mortality_scope USING(patient_id)
            WHERE {column} IS NOT NULL GROUP BY patient_id
        """,
            [domain],
        )
    con.execute("""
        INSERT INTO mortality_activity
        SELECT patient_id, max(last_event_datetime)::DATE,
               concat('recorded_activity_', logical_domain), false
        FROM patient_observability SEMI JOIN mortality_scope USING(patient_id)
        WHERE last_event_datetime IS NOT NULL GROUP BY patient_id, logical_domain
    """)


def _patient_file_inventory(con):
    has_table = con.execute("""
        SELECT count(*) FROM information_schema.tables
        WHERE table_name='canonical_source_file_audit'
    """).fetchone()[0]
    if not has_table:
        return []
    return con.execute("""
        SELECT source_file, source_file_sha256, column_names, row_count
        FROM canonical_source_file_audit
        WHERE logical_domain='patient' ORDER BY source_file
    """).fetchall()


def _stage_patient_records(con, files):
    # The canonical schema is fixed, so its NULL column alone cannot show
    # whether this particular export actually supplied the field.
    fallback = [
        (Path(path), "month_year_death" in next(csv.reader([header])))
        for path, header in con.execute("""
            SELECT path, header FROM source_file_inventory WHERE domain='patient'
        """).fetchall()
    ]
    audited = {
        name: "month_year_death" in json.loads(cols) for name, _, cols, _ in files
    }
    con.execute("""
        CREATE TEMP TABLE mortality_patient_headers(
            source_file VARCHAR, present BOOLEAN)
    """)
    headers = []
    for (name,) in con.execute(
        "SELECT DISTINCT source_file FROM source_patient"
    ).fetchall():
        if not name:
            continue
        rel = Path(name)
        # Canonical source filenames are relative to the governed input root,
        # while work-manifest names can be absolute; match whole suffix components.
        matches = {
            v for path, v in fallback if path.parts[-len(rel.parts) :] == rel.parts
        }
        if len(matches) > 1:
            raise ValueError("Ambiguous patient source headers in the work inventory")
        has = audited.get(name)
        if has is not None and matches and has not in matches:
            raise ValueError(
                "Canonical and work inventories disagree on patient headers"
            )
        headers.append((name, has if has is not None else next(iter(matches), False)))
    if headers:
        con.executemany("INSERT INTO mortality_patient_headers VALUES (?,?)", headers)
    con.execute("""
        CREATE TEMP TABLE mortality_death_records AS
        SELECT s.patient_id, month_year_death AS raw_month,
               NULL::VARCHAR AS death_source,
               s.source_record_id, s.source_file, s.source_row_number, s.source_id,
               month_year_death IS NOT NULL OR coalesce(h.present,false)
                   AS death_month_available
        FROM source_patient s SEMI JOIN mortality_scope USING(patient_id)
        LEFT JOIN mortality_patient_headers h ON s.source_file=h.source_file
    """)


def _patient_lineage(con, raw_root, files, *, death_token_origins=False):
    # Keep supplementary raw-origin strata out of the canonical product.
    con.execute("""
        CREATE TEMP TABLE mortality_audit_origin_records(
            patient_id VARCHAR, raw_origin VARCHAR)
    """)
    con.execute("""
        CREATE TEMP VIEW mortality_audit_death_origin AS
        SELECT patient_id,
               to_json(list(DISTINCT raw_origin ORDER BY raw_origin))::VARCHAR
            AS audit_raw_death_source
        FROM mortality_audit_origin_records GROUP BY patient_id
    """)
    if death_token_origins:
        con.execute("""
            CREATE TEMP TABLE mortality_token_origins(
                patient_id VARCHAR, raw_month VARCHAR, raw_origin VARCHAR)
        """)
    if not files:
        return {"status": "authenticated_patient_file_inventory_unavailable"}
    result = {
        "status": "inventory_only",
        "files": len(files),
        "death_origin_in_raw_header": any(
            "death_date_source_id" in json.loads(row[2]) for row in files
        ),
        "death_origin_in_all_raw_headers": all(
            "death_date_source_id" in json.loads(row[2]) for row in files
        ),
        "death_month_in_all_raw_headers": all(
            "month_year_death" in json.loads(row[2]) for row in files
        ),
    }
    if raw_root is None:
        return result
    root = no_symlinks(raw_root).resolve(strict=True)
    mismatches = 0
    checked = []
    for relative, expected_hash, headers, expected_rows in files:
        path = no_symlinks(root / relative).resolve(strict=True)
        if not root.is_dir() or not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Unsafe raw patient path in canonical inventory")
        before = file_identity(path)
        if digest(path) != expected_hash:
            raise ValueError("Raw patient file differs from authenticated inventory")
        # Stable logical CSV row numbers identify original records even when
        # the patient key repeats. The raw reader treats empty CSV fields as NULL.
        origin_field = (
            "death_date_source_id"
            if "death_date_source_id" in json.loads(headers)
            else "NULL::VARCHAR"
        )
        month_field = (
            "month_year_death"
            if "month_year_death" in json.loads(headers)
            else "NULL::VARCHAR"
        )
        query = f"""
            CREATE OR REPLACE TEMP TABLE mortality_raw_patient_file AS
            SELECT row_number() OVER () AS source_row_number,
                   patient_id, {month_field} AS raw_month,
                   {origin_field} AS raw_origin
            FROM read_csv({literal(path)}, all_varchar=true,
                          header=true, parallel=false)
        """
        con.execute(query)
        if (
            con.execute("SELECT count(*) FROM mortality_raw_patient_file").fetchone()[0]
            != expected_rows
        ):
            raise ValueError(
                "Raw patient row count differs from authenticated inventory"
            )
        mismatches += con.execute(
            """
            WITH raw AS (
                SELECT source_row_number, patient_id, raw_month
                FROM mortality_raw_patient_file
                SEMI JOIN mortality_scope USING(patient_id)
            ), projected AS (
                SELECT source_row_number, patient_id, raw_month
                FROM mortality_death_records
                WHERE source_file=?
            )
            SELECT count(*) FROM (
                (SELECT * FROM raw EXCEPT ALL SELECT * FROM projected)
                UNION ALL (SELECT * FROM projected EXCEPT ALL SELECT * FROM raw)
            )
        """,
            [relative],
        ).fetchone()[0]
        if (
            before != file_identity(path)
            or digest(path) != expected_hash
            or before != file_identity(path)
        ):
            raise ValueError("Raw patient file changed during mortality lineage check")
        con.execute("""
            INSERT INTO mortality_audit_origin_records
            SELECT DISTINCT patient_id, raw_origin FROM mortality_raw_patient_file
            SEMI JOIN mortality_scope USING(patient_id)
            WHERE nullif(trim(raw_origin),'') IS NOT NULL
        """)
        if death_token_origins:
            con.execute("""
                INSERT INTO mortality_token_origins
                SELECT DISTINCT patient_id, raw_month, raw_origin
                FROM mortality_raw_patient_file
                SEMI JOIN mortality_scope USING(patient_id)
                WHERE raw_month IS NOT NULL AND trim(raw_month) NOT IN ('', '0')
            """)
        checked.append(expected_hash)
    con.execute("DROP TABLE mortality_raw_patient_file")
    if mismatches:
        raise ValueError(
            "Raw patient death tokens differ from the canonical projection"
        )
    return {
        **result,
        "status": "verified_raw_records",
        "file_sha256": checked,
        "raw_projection_differences": mismatches,
    }


def _legacy_lineage(con, config):
    path = config.get("compatibility_database")
    if path is None:
        return {"status": "authenticated_compatibility_companion_not_supplied"}
    path = no_symlinks(path)
    parent = json.loads((Path(config["parent_bundle"]) / "manifest.json").read_bytes())
    receipt = validate_companion(path)
    if receipt != parent["compatibility"]:
        raise ValueError("Compatibility source differs from accepted encounter parent")
    before = file_identity(path)
    con.execute(f"ATTACH {literal(path)} AS mortality_compat (READ_ONLY)")
    try:
        # Cross-file disagreement uses *all* original text rows for a scoped
        # key. Comparing only the selected parent row would hide this problem.
        data = con.execute("""
            WITH selected AS (
                SELECT DISTINCT patient_id, encounter_id FROM mortality_indices
            ), by_key AS (
                SELECT patient_id, encounter_id, count(*) AS records,
                       count(DISTINCT compatibility_output_key) AS files,
                       count(DISTINCT coalesce(death_year_month,'')) AS months,
                       count(DISTINCT coalesce(qualify_date,'')) AS dates
                FROM mortality_compat.compatibility_input
                SEMI JOIN selected USING(patient_id,encounter_id)
                GROUP BY patient_id,encounter_id
            )
            SELECT count(*), count(*) FILTER (WHERE files>1),
                   count(*) FILTER (WHERE files>1 AND months>1),
                   count(*) FILTER (WHERE files>1 AND dates>1),
                   (SELECT count(*) FROM selected
                    ANTI JOIN by_key USING(patient_id,encounter_id))
            FROM by_key
        """).fetchone()
    finally:
        con.execute("DETACH mortality_compat")
    if (
        before != file_identity(path)
        or digest(path) != receipt["database_sha256"]
        or before != file_identity(path)
    ):
        raise ValueError("Compatibility input changed during mortality audit")
    return {
        "status": "verified",
        "database_sha256": receipt["database_sha256"],
        **dict(
            zip(
                (
                    "linked_composite_keys",
                    "multi_file_keys",
                    "cross_file_death_token_disagreement_keys",
                    "cross_file_qualifying_day_disagreement_keys",
                    "accepted_keys_absent_from_bridge",
                ),
                data,
                strict=True,
            )
        ),
    }


def stage_inputs(connection, parent_features: dict[str, str], config: dict) -> dict:
    """Stage accepted indices, source records and tiered survival evidence."""
    _parents(connection, parent_features)
    files = _patient_file_inventory(connection)
    _stage_patient_records(connection, files)
    _stage_encounters(connection)
    return {
        "raw_patient_lineage": _patient_lineage(
            connection, config.get("raw_input_root"), files
        ),
        "legacy_cross_file": _legacy_lineage(connection, config),
        "canonical_death_origin_available": False,
        "canonical_record_source_id_available": True,
        "organization_identifier_available": False,
        "study_gas_co2_strata_available": False,
        "credible_role": "nonderived_hco_inpatient_or_emergency_encounter_start_v1",
        "candidate_roles": [
            "encounter_flow",
            "other_encounter_start",
            "lab_result_recorded",
            "vital_recorded",
            "recorded_activity_by_domain",
        ],
    }
