"""Discrete calendar-day bounds for captured mortality in accepted encounters."""

from __future__ import annotations

import re
from datetime import date

import duckdb

HORIZONS = (30, 60, 90, 365)
POLICIES = ("conservative_observed_v1", "index_only_v1")
PREFIX = "mortality_v2_"


def _fields(columns: dict[str, str]) -> dict[str, str]:
    return {PREFIX + name: dtype for name, dtype in columns.items()}


PATIENT_SCHEMA = {
    "patient_id": "VARCHAR",
    **_fields(
        {
            "death_month_raw": "VARCHAR",
            "death_month_convention": "VARCHAR",
            "death_record_state": "VARCHAR",
            "patient_linked": "BOOLEAN",
            "death_month_available": "BOOLEAN",
            "death_source": "VARCHAR",
            "death_records_json": "VARCHAR",
            "death_record_count": "BIGINT",
            "distinct_source_records": "BIGINT",
            "distinct_valid_months": "BIGINT",
            "malformed_record_count": "BIGINT",
            "empty_record_count": "BIGINT",
            "death_date_lower_raw": "DATE",
            "death_date_upper_raw": "DATE",
            "last_confirmed_alive_date": "DATE",
            "last_independent_alive_date": "DATE",
            "last_verified_index_date": "DATE",
            "alive_evidence_count": "BIGINT",
            "last_independent_alive_domain": "VARCHAR",
            "alive_evidence_policy": "VARCHAR",
            "last_recorded_activity_date": "DATE",
            "latest_candidate_date": "DATE",
            "candidate_contradiction": "BOOLEAN",
            "verified_contradiction": "BOOLEAN",
            "patient_death_date_lower": "DATE",
        }
    ),
}
ENCOUNTER_SCHEMA = {
    "variant": "VARCHAR",
    "index_event_id": "VARCHAR",
    "patient_id": "VARCHAR",
    "encounter_id": "VARCHAR",
    **{name: dtype for name, dtype in PATIENT_SCHEMA.items() if name != "patient_id"},
    **_fields(
        {
            "index_date": "DATE",
            "anchor": "VARCHAR",
            "index_verified": "BOOLEAN",
            "death_date_lower": "DATE",
            "death_date_upper": "DATE",
            "chronology_conflict": "BOOLEAN",
            "conflict_reason": "VARCHAR",
            "admin_cutoff": "DATE",
        }
    ),
}
for horizon in HORIZONS:
    ENCOUNTER_SCHEMA.update(
        _fields(
            {
                f"{horizon}d_{suffix}": dtype
                for suffix, dtype in {
                    "state": "VARCHAR",
                    "coverage": "VARCHAR",
                    "lower": "TINYINT",
                    "upper": "TINYINT",
                    "prob_uniform": "DOUBLE",
                    "midpoint": "TINYINT",
                    "survival_confirmed": "BOOLEAN",
                    "survival_basis": "VARCHAR",
                }.items()
            }
        )
    )


def _reported_bound(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{6}", value):
        raise ValueError("Documented death month limit must be YYYYMM")
    date(int(value[:4]), int(value[4:]), 1)
    return value


def _projection(schema: dict[str, str]) -> str:
    return ", ".join(
        f'CAST("{name.removeprefix(PREFIX)}" AS {dtype}) AS "{name}"'
        for name, dtype in schema.items()
    )


def classify(
    connection: duckdb.DuckDBPyConnection,
    cutoff: date | None,
    *,
    partitions: int = 8,
    evidence_policy: str = POLICIES[0],
    min_reported_month: str | None = None,
    max_reported_month: str | None = None,
) -> None:
    """Materialize patient and encounter tables from the staged inputs."""
    if evidence_policy not in POLICIES:
        raise ValueError("Unknown mortality alive-evidence policy")
    low, high = _reported_bound(min_reported_month), _reported_bound(max_reported_month)
    if low and high and low > high:
        raise ValueError("Reversed documented death month limits")

    if type(partitions) is not int or not 1 <= partitions <= 1024:
        raise ValueError("Invalid mortality patient partition count")

    # Route each bounded source projection once. Contiguous buckets let DuckDB
    # skip unrelated row groups when processing a patient partition.
    for name in ("indices", "death_records", "activity"):
        connection.execute(f"""
            CREATE OR REPLACE TEMP TABLE mortality_routed_{name} AS
            SELECT *, (hash(patient_id) % {partitions})::INTEGER AS mortality_bucket
            FROM mortality_{name} ORDER BY mortality_bucket
            """)

    for bucket in range(partitions):
        for name in ("indices", "death_records", "activity"):
            connection.execute(f"""
                CREATE OR REPLACE TEMP VIEW mortality_slice_{name} AS
                SELECT * FROM mortality_routed_{name} WHERE mortality_bucket={bucket}
                """)
        _classify_slice(connection, cutoff, evidence_policy, low, high, bucket)

    for name in ("patients", "encounters"):
        connection.execute(f"""
            CREATE OR REPLACE TEMP VIEW mortality_{name} AS
            SELECT * EXCLUDE (mortality_bucket) FROM mortality_routed_{name}
            """)


def _stage_months(connection, low, high):
    # The sorted provenance list for one patient cannot be split across buckets.
    # Process a complete patient history before mapping either encounter variant.
    connection.execute(
        """
        CREATE OR REPLACE TEMP TABLE mortality_months AS
        WITH parsed AS (
            SELECT *, raw_month IS NULL OR trim(raw_month) IN ('', '0') AS empty_token,
                   CASE WHEN regexp_full_match(raw_month, '[0-9]{6}')
                         AND raw_month >= '000102'
                         AND raw_month BETWEEN coalesce(?,'000102')
                                           AND coalesce(?,'999912')
                        THEN try_strptime(raw_month, '%Y%m')::DATE END AS reported
            FROM mortality_slice_death_records
        )
        SELECT patient_id, count(*) AS record_count,
               count(DISTINCT source_record_id) AS distinct_records,
               bool_and(death_month_available IS TRUE) AS month_available,
               count(*) FILTER (WHERE empty_token AND death_month_available)
                   AS empty_count,
               count(*) FILTER (WHERE NOT empty_token AND reported IS NULL) AS bad,
               count(DISTINCT reported) AS months, min(reported) AS sole_month,
               CASE WHEN count(DISTINCT raw_month) = 1 THEN min(raw_month) END AS raw,
               string_agg(DISTINCT death_source, ',' ORDER BY death_source) AS origin,
               to_json(list(struct_pack(token := raw_month, origin := death_source,
                          source_record_id := source_record_id)
                          ORDER BY source_record_id, raw_month, death_source))
                          AS records
        FROM parsed GROUP BY patient_id
        """,
        [low, high],
    )


DEATH_RECORD_STATE = """
CASE WHEN m.month_available IS NOT TRUE THEN 'source_unavailable'
     WHEN m.months > 1 THEN 'conflicting'
     WHEN m.months = 1 AND m.bad > 0 THEN 'mixed_valid_malformed'
     WHEN m.bad > 0 THEN 'malformed' WHEN m.months = 1 THEN 'valid'
     ELSE 'no_record' END
"""


def _classify_slice(connection, cutoff, evidence_policy, low, high, bucket):
    _stage_months(connection, low, high)
    connection.execute(
        """
        CREATE OR REPLACE TEMP TABLE mortality_history AS
        WITH qualified AS (
            SELECT *, (credible IS TRUE AND ?) AS use_for_survival
            FROM mortality_slice_activity
        )
        SELECT patient_id, max(event_date) AS last_activity,
               max(event_date) FILTER (WHERE credible IS NOT TRUE) AS last_candidate,
               max(event_date) FILTER (WHERE use_for_survival) AS independent,
               count(event_date) FILTER (WHERE use_for_survival) AS evidence_count,
               first(domain ORDER BY event_date DESC, domain ASC)
                   FILTER (WHERE use_for_survival AND event_date IS NOT NULL) AS domain
        FROM qualified GROUP BY patient_id
        """,
        [evidence_policy == POLICIES[0]],
    )
    connection.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE mortality_patient_base AS
        WITH indices AS (
            SELECT patient_id, max(index_date) FILTER (WHERE index_verified) AS idx,
                   max(index_date) FILTER (WHERE index_verified IS NOT TRUE)
                       AS candidate
            FROM mortality_slice_indices GROUP BY patient_id
        ), evidence AS (
            SELECT i.patient_id, m.raw AS death_month_raw,
                'following_month' AS death_month_convention,
                {DEATH_RECORD_STATE} AS death_record_state,
                m.patient_id IS NOT NULL AS patient_linked,
                coalesce(month_available,false) AS death_month_available,
                origin AS death_source,
                records AS death_records_json,
                coalesce(record_count,0) AS death_record_count,
                coalesce(distinct_records,0) AS distinct_source_records,
                coalesce(months,0) AS distinct_valid_months,
                coalesce(bad,0) AS malformed_record_count,
                coalesce(empty_count,0) AS empty_record_count,
                CASE WHEN month_available AND months=1 AND bad=0 THEN
                    (sole_month - INTERVAL 1 MONTH)::DATE END AS death_date_lower_raw,
                CASE WHEN month_available AND months=1 AND bad=0 THEN sole_month-1 END
                    AS death_date_upper_raw,
                greatest(independent,idx) AS last_confirmed_alive_date,
                independent AS last_independent_alive_date,
                idx AS last_verified_index_date,
                coalesce(evidence_count,0) AS alive_evidence_count,
                domain AS last_independent_alive_domain, ? AS alive_evidence_policy,
                last_activity AS last_recorded_activity_date,
                greatest(last_candidate,candidate) AS latest_candidate_date
            FROM indices i LEFT JOIN mortality_months m USING (patient_id)
            LEFT JOIN mortality_history USING (patient_id)
        )
        SELECT *, latest_candidate_date > death_date_upper_raw
                   AS candidate_contradiction,
               coalesce(last_confirmed_alive_date > death_date_upper_raw, false)
                   AND death_record_state='valid' AS verified_contradiction,
               CASE WHEN death_record_state='valid' THEN
                   greatest(death_date_lower_raw,last_confirmed_alive_date) END
                   AS patient_death_date_lower
        FROM evidence
        """,
        [evidence_policy],
    )
    _append_partition(
        connection,
        "patients",
        _projection(PATIENT_SCHEMA),
        "mortality_patient_base",
        bucket,
    )
    connection.execute(
        """
        CREATE OR REPLACE TEMP TABLE mortality_index_base AS
        SELECT i.variant, i.index_event_id, i.encounter_id, p.*, i.index_date,
            'qualifying_event' AS anchor, i.index_verified,
            CASE WHEN i.index_date IS NOT NULL AND (verified_contradiction OR
                 patient_death_date_lower >= i.index_date) THEN patient_death_date_lower
                 END AS death_date_lower,
            death_date_upper_raw AS death_date_upper,
            verified_contradiction AS chronology_conflict,
            CASE WHEN last_independent_alive_date > death_date_upper_raw AND
                      last_verified_index_date > death_date_upper_raw
                      THEN 'clinical_and_index_after_interval'
                 WHEN last_independent_alive_date > death_date_upper_raw
                      THEN 'clinical_after_interval'
                 WHEN last_verified_index_date > death_date_upper_raw
                      THEN 'verified_index_after_interval' END AS conflict_reason,
            ?::DATE AS admin_cutoff
        FROM mortality_slice_indices i JOIN mortality_patient_base p USING (patient_id)
        """,
        [cutoff],
    )
    # Apply the same calendar arithmetic and state priorities at every horizon.
    horizon_sql = ", ".join(_horizon_columns(h) for h in HORIZONS)
    _append_partition(
        connection,
        "encounters",
        _projection(ENCOUNTER_SCHEMA),
        f"(SELECT *, {horizon_sql} FROM mortality_index_base)",
        bucket,
    )
    for table in (
        "mortality_index_base",
        "mortality_patient_base",
        "mortality_history",
        "mortality_months",
    ):
        connection.execute(f"DROP TABLE {table}")


def _append_partition(connection, name, columns, source, bucket):
    table = f"mortality_routed_{name}"
    command = (
        f"CREATE OR REPLACE TEMP TABLE {table} AS"
        if bucket == 0
        else f"INSERT INTO {table}"
    )
    connection.execute(
        f"{command} SELECT {columns}, {bucket}::INTEGER AS mortality_bucket "
        f"FROM {source}"
    )


def _horizon_columns(days: int) -> str:
    prefix = f"h{days}"
    h = f"{prefix}_end"
    state = f"{prefix}_state"
    coverage = f"{prefix}_coverage"
    # Use unquoted h-prefixed calculation names, then expose the codebook names.
    return f"""
        index_date + {days} AS {h},
        CASE WHEN admin_cutoff IS NULL OR {h} IS NULL THEN 'unknown'
             WHEN admin_cutoff >= {h} THEN 'complete' ELSE 'incomplete'
             END AS {coverage},
        CASE WHEN index_date IS NULL THEN NULL
             WHEN last_confirmed_alive_date > {h} THEN 'clinical'
             WHEN NOT chronology_conflict AND patient_death_date_lower > {h}
                 THEN 'recorded_death_after_window'
             WHEN death_record_state='valid' AND NOT chronology_conflict
                   AND death_date_lower IS NULL THEN NULL
             WHEN death_record_state IN ('valid','no_record') THEN 'unconfirmed'
             END AS {prefix}_basis,
        CASE WHEN index_date IS NULL THEN 'index_unavailable'
             WHEN death_record_state NOT IN ('valid','no_record')
                  THEN death_record_state
             WHEN chronology_conflict THEN 'chronology_conflict'
             WHEN death_record_state='valid' AND death_date_lower IS NULL
                  THEN 'index_evidence_unverified'
             WHEN {coverage}='unknown' THEN 'unknown_horizon'
             WHEN death_date_upper <= {h} AND death_date_upper <= admin_cutoff
                  THEN 'definite_in_window'
             WHEN {coverage}='incomplete' THEN 'incomplete_horizon'
             WHEN death_record_state='no_record' AND {prefix}_basis='clinical'
                  THEN 'no_record_survival_confirmed'
             WHEN death_record_state='no_record' THEN 'no_record_survival_unconfirmed'
             WHEN death_date_lower > {h} THEN 'recorded_death_after_window'
             ELSE 'possible_in_window' END AS {state},
        {state} AS "{days}d_state", {coverage} AS "{days}d_coverage",
        {prefix}_basis AS "{days}d_survival_basis",
        {prefix}_basis <> 'unconfirmed' AS "{days}d_survival_confirmed",
        CASE WHEN {state}='definite_in_window' THEN 1
             WHEN {state} IN ('possible_in_window','recorded_death_after_window',
                              'no_record_survival_confirmed',
                              'no_record_survival_unconfirmed')
                  THEN 0 END AS "{days}d_lower",
        CASE WHEN {state}='possible_in_window' THEN 1
             ELSE "{days}d_lower" END AS "{days}d_upper",
        CASE WHEN {state}='possible_in_window' THEN
               ({h}-death_date_lower+1)::DOUBLE / (death_date_upper-death_date_lower+1)
             ELSE "{days}d_lower" END AS "{days}d_prob_uniform",
        CASE WHEN {state}='possible_in_window' THEN
            (death_date_lower + ((death_date_upper-death_date_lower)//2)::INTEGER
             <= {h})::INTEGER ELSE "{days}d_lower" END AS "{days}d_midpoint"
        """
