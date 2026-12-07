"""Compare adjacent death-month conventions on the same accepted population."""

from __future__ import annotations

from pathlib import Path

import duckdb

from .report import _DAY_UNITS, _export, _partial, _pool

HORIZONS = (60, 90)


def stage_comparison_units(
    con: duckdb.DuckDBPyConnection, bucket: int, *, encounter_rows_only: bool = False
) -> None:
    grains = (
        "(VALUES ('encounter'))"
        if encounter_rows_only
        else "(VALUES ('encounter'), ('patient'))"
    )
    # Each patient appears in exactly one hash bucket, even across both variants.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE encoding_unit AS
        WITH patients AS (
            SELECT * FROM encoding_patients WHERE mortality_bucket={bucket}
        ), gas AS (
            SELECT g.patient_id, max(day) AS latest_gas, count(*) AS gas_days,
                count(*) FILTER (WHERE day>=reported_month
                    AND day<reported_month+INTERVAL 1 MONTH) AS days_in_m,
                count(*) FILTER (WHERE day>=reported_month+INTERVAL 1 MONTH)
                    AS days_after_m
            FROM encoding_gas_days g JOIN patients p USING(patient_id)
            WHERE g.mortality_bucket={bucket} GROUP BY g.patient_id
        ), gas_keys AS (
            SELECT g.patient_id,
                count(DISTINCT encounter_id) FILTER (WHERE encounter_linked
                    AND day>=reported_month+INTERVAL 1 MONTH) AS linked_after,
                count(DISTINCT day) FILTER (WHERE NOT encounter_linked
                    AND day>=reported_month+INTERVAL 1 MONTH) AS unlinked_days_after
            FROM encoding_gas_encounters g JOIN patients p USING(patient_id)
            WHERE g.mortality_bucket={bucket} GROUP BY g.patient_id
        ), acute AS (
            SELECT a.patient_id, max(day) AS latest_acute,
                count(DISTINCT encounter_id) FILTER (
                    WHERE day>=reported_month+INTERVAL 1 MONTH) AS acute_after
            FROM encoding_acute_days a JOIN patients p USING(patient_id)
            WHERE a.mortality_bucket={bucket} GROUP BY a.patient_id
        ), indices AS (
            SELECT i.*, row_number() OVER (
                PARTITION BY variant, patient_id ORDER BY index_date NULLS LAST,
                    encounter_id, index_event_id) AS patient_index
            FROM encoding_indices i WHERE mortality_bucket={bucket}
        ), joined AS (
            SELECT i.*, p.death_record_state AS record_state, p.reported_month,
                p.birth_year, p.death_origin, latest_gas, latest_acute,
                coalesce(gas_days,0) AS gas_days, coalesce(days_in_m,0) AS days_in_m,
                coalesce(days_after_m,0) AS days_after_m,
                coalesce(linked_after,0) AS linked_after,
                coalesce(unlinked_days_after,0) AS unlinked_days_after,
                coalesce(acute_after,0) AS acute_after,
                greatest(latest_gas, latest_acute,
                    CASE WHEN index_verified OR index_gas_modality<>'none'
                         THEN index_date END) AS alive_through,
                (reported_month-INTERVAL 1 MONTH)::DATE AS prior_start,
                reported_month-1 AS prior_end,
                ((reported_month+INTERVAL 1 MONTH)::DATE-1) AS reported_end
            FROM indices i JOIN patients p USING(patient_id)
            LEFT JOIN gas USING(patient_id) LEFT JOIN gas_keys USING(patient_id)
            LEFT JOIN acute USING(patient_id)
        )
        SELECT j.*, g.grain,
            CASE WHEN index_date IS NULL THEN 'missing_index'
                 WHEN index_gas_modality<>'none' THEN 'gas_on_index'
                 WHEN index_verified THEN 'verified_acute_index'
                 WHEN latest_gas=index_date THEN 'same_day_patient_gas'
                 WHEN alive_through>=index_date THEN 'other_care_on_or_after_index'
                 ELSE 'unverified' END AS index_evidence
        FROM joined j CROSS JOIN {grains} g(grain)
        WHERE g.grain='encounter' OR patient_index=1
        """)


# Cross origin with the setting and calendar variables explicitly. A single
# reported year refers to the same year for all indices of a patient.
_STRATA = """
    LATERAL (VALUES ('overall','all'), ('death_origin',death_origin),
        ('setting',setting),
        ('index_year',strftime(index_date,'%Y')),
        ('index_month',strftime(index_date,'%Y-%m')),
        ('death_origin_calendar_month',
            death_origin || '|' || strftime(index_date,'%Y-%m')),
        ('death_origin_setting',death_origin || '|' || setting),
        ('death_origin_report_year',
            death_origin || '|' || strftime(reported_month,'%Y')),
        ('death_origin_setting_report_year',
            death_origin || '|' || setting || '|' || strftime(reported_month,'%Y')))
    s(dimension,stratum)
"""


def _event_gaps(con, bucket):
    con.execute("""
        CREATE OR REPLACE TEMP TABLE encoding_anchor AS
        SELECT u.*, a.anchor_role, a.anchor_date,
            date_diff('month',a.anchor_date,reported_month) AS month_gap,
            a.anchor_date-prior_end AS prior_days_after_end,
            a.anchor_date-reported_end AS reported_days_after_end
        FROM encoding_unit u, LATERAL (VALUES
            ('index',index_date), ('index_gas',
                CASE WHEN index_gas_modality<>'none' THEN index_date END),
            ('latest_gas',latest_gas), ('latest_acute',latest_acute)
        ) a(anchor_role,anchor_date)
        WHERE record_state='valid'
        """)
    _partial(
        con,
        "encoding_gaps",
        f"""
        SELECT variant,grain,anchor_role,dimension,stratum,month_gap,count(*) AS units
        FROM encoding_anchor, {_STRATA}
        WHERE stratum IS NOT NULL GROUP BY ALL
        """,
        first=bucket == 0,
    )
    _partial(
        con,
        "encoding_days",
        """
        SELECT variant,grain,anchor_role,death_origin,month_gap,prior_days_after_end,
            reported_days_after_end,count(*) AS units
        FROM encoding_anchor GROUP BY ALL
        """,
        first=bucket == 0,
    )


def _residual_evidence(con, bucket):
    _partial(
        con,
        "encoding_residuals",
        f"""
        WITH evidence AS (
            SELECT *,
                CASE WHEN latest_gas IS NULL THEN 'no_gas'
                     WHEN latest_gas<reported_month THEN 'before_reported_month'
                     WHEN latest_gas<=reported_end THEN 'inside_reported_month'
                     ELSE 'after_reported_month' END AS gas_residual,
                CASE WHEN latest_acute IS NULL THEN 'no_acute'
                     WHEN latest_acute<reported_month THEN 'before_reported_month'
                     WHEN latest_acute<=reported_end THEN 'inside_reported_month'
                     ELSE 'after_reported_month' END AS acute_residual,
                CASE WHEN latest_gas BETWEEN reported_month AND reported_end
                     THEN day(latest_gas) END AS latest_gas_day_in_m,
                CASE WHEN birth_year IS NULL THEN 'unknown'
                     WHEN year(reported_month)<birth_year THEN 'precedes_birth_year'
                     WHEN year(reported_month)=birth_year THEN 'birth_year'
                     ELSE 'after_birth_year' END AS reported_year_vs_birth,
                CASE WHEN birth_year IS NULL THEN 'unknown'
                     WHEN year(prior_start)<birth_year THEN 'precedes_birth_year'
                     WHEN year(prior_start)=birth_year THEN 'birth_year'
                     ELSE 'after_birth_year' END AS prior_year_vs_birth
            FROM encoding_unit WHERE record_state='valid'
        )
        SELECT variant,grain,dimension,stratum,gas_residual,acute_residual,
            latest_gas_day_in_m,days_in_m AS gas_days_in_reported_month,
            days_after_m AS gas_days_after_reported_month,
            linked_after AS linked_gas_encounters_after_month,
            unlinked_days_after AS unlinked_gas_days_after_month,
            acute_after AS acute_encounters_after_month,reported_year_vs_birth,
            prior_year_vs_birth,
            count(*) AS units
        FROM evidence, {_STRATA}
        WHERE stratum IS NOT NULL GROUP BY ALL
        """,
        first=bucket == 0,
    )


def _state(convention: str) -> str:
    lo, hi = f"{convention}_lower", f"{convention}_end"
    return f"""
        CASE WHEN index_date IS NULL THEN 'missing_index'
             WHEN record_state='no_record' THEN 'no_record'
             WHEN record_state<>'valid' OR reported_month IS NULL THEN 'invalid_source'
             WHEN {lo}>{hi} THEN 'contradiction'
             WHEN {hi}<index_date THEN 'before'
             WHEN {lo}>horizon_day THEN 'after'
             WHEN {lo}>=index_date AND {hi}<=horizon_day THEN 'definite'
             ELSE 'possible' END
        """


def _units(convention: str) -> str:
    lo, hi = f"{convention}_lower", f"{convention}_end"
    return f"""
        CASE WHEN {convention}_state='definite' THEN {_DAY_UNITS}
             WHEN {convention}_state IN ('no_record','before','after') THEN 0
             WHEN {convention}_state='possible' THEN
                 ({_DAY_UNITS}//({hi}-{lo}+1)) *
                 (least({hi},horizon_day)-greatest({lo},index_date)+1) END
        """


def stage_window_states(con, days):
    # Each convention is an independent daily support with the same patient
    # evidence and window. A credible observation does not exclude same-day death.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE encoding_window AS
        WITH bounds AS (
            SELECT *, {days} AS horizon, index_date+{days} AS horizon_day,
                greatest(prior_start,alive_through) AS prior_lower,
                greatest(reported_month,alive_through) AS reported_lower
            FROM encoding_unit
        ), states AS (
            SELECT *, {_state("prior")} AS prior_state,
                {_state("reported")} AS reported_state
            FROM bounds
        )
        SELECT *, {_units("prior")}::BIGINT AS prior_units,
            {_units("reported")}::BIGINT AS reported_units,
            CASE
                WHEN prior_state='no_record' THEN 'no_record'
                WHEN prior_state IN ('invalid_source','missing_index')
                     OR (prior_state='contradiction' AND reported_state='contradiction')
                     THEN 'unresolved'
                WHEN prior_state IN ('definite','contradiction')
                     AND reported_state IN ('definite','contradiction') THEN 'definite'
                WHEN prior_state IN ('before','after','contradiction')
                     AND reported_state IN ('before','after','contradiction')
                     THEN 'outside'
                ELSE 'possible' END AS union_state
        FROM states
        """)


def _window_summaries(con, bucket, days):
    stage_window_states(con, days)
    _partial(
        con,
        "encoding_windows",
        f"""
        SELECT variant,grain,horizon,dimension,stratum,prior_state,reported_state,
            union_state,count(*) AS units,sum(prior_units) AS prior_prob_uniform_sum,
            count(prior_units) AS prior_prob_n,
            sum(reported_units) AS reported_prob_uniform_sum,
            count(reported_units) AS reported_prob_n
        FROM encoding_window, {_STRATA} WHERE stratum IS NOT NULL GROUP BY ALL
        """,
        first=bucket == 0 and days == HORIZONS[0],
    )


def _fixed_denominator_bounds(con):
    # Unresolved observations enter the fixed-denominator sensitivity extrema.
    # This is a captured-record proxy; unrecorded deaths are unidentifiable.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE encoding_bounds AS
        WITH components AS (
            SELECT variant,grain,horizon,dimension,stratum,h.convention,h.state,units
            FROM encoding_windows, LATERAL (VALUES
                ('prior_month',prior_state),('reported_month',reported_state),
                ('either_month',union_state)) h(convention,state)
        ), counts AS (
            SELECT variant,grain,horizon,dimension,stratum,convention,
                sum(units) AS denominator,
                sum(CASE WHEN state='definite' THEN units ELSE 0 END) AS definite,
                sum(CASE WHEN state='possible' THEN units ELSE 0 END) AS possible,
                sum(CASE WHEN state IN (
                    'contradiction','missing_index','invalid_source','unresolved')
                    THEN units ELSE 0 END) AS unresolved,
                sum(CASE WHEN state='no_record' THEN units ELSE 0 END) AS no_record,
                sum(CASE WHEN state IN ('after','before','outside')
                    THEN units ELSE 0 END) AS outside
            FROM components GROUP BY ALL
        )
        SELECT *, definite AS lower_events,
            definite+possible+unresolved AS upper_events,
            definite/denominator AS lower_fraction,
            (definite+possible+unresolved)/denominator AS upper_fraction
        FROM counts
        """)


_KEYS = {
    "encoding_coverage": (
        "variant",
        "grain",
        "index_evidence",
        "index_gas_modality",
        "record_state",
        "death_origin",
        "has_gas",
        "has_acute",
    ),
    "encoding_gaps": (
        "variant",
        "grain",
        "anchor_role",
        "dimension",
        "stratum",
        "month_gap",
    ),
    "encoding_days": (
        "variant",
        "grain",
        "anchor_role",
        "death_origin",
        "month_gap",
        "prior_days_after_end",
        "reported_days_after_end",
    ),
    "encoding_residuals": (
        "variant",
        "grain",
        "dimension",
        "stratum",
        "gas_residual",
        "acute_residual",
        "latest_gas_day_in_m",
        "gas_days_in_reported_month",
        "gas_days_after_reported_month",
        "linked_gas_encounters_after_month",
        "unlinked_gas_days_after_month",
        "acute_encounters_after_month",
        "reported_year_vs_birth",
        "prior_year_vs_birth",
    ),
    "encoding_windows": (
        "variant",
        "grain",
        "horizon",
        "dimension",
        "stratum",
        "prior_state",
        "reported_state",
        "union_state",
    ),
}


def write_encoding_comparison(
    con: duckdb.DuckDBPyConnection, output_dir: Path, *, partitions: int
) -> None:
    """Write aggregate-only paired chronology, coverage, and 60/90-day summaries."""
    if not isinstance(partitions, int) or partitions < 1:
        raise ValueError("A positive patient partition count is required")
    for bucket in range(partitions):
        stage_comparison_units(con, bucket)
        _partial(
            con,
            "encoding_coverage",
            """
            SELECT variant,grain,index_evidence,index_gas_modality,
                record_state,death_origin,latest_gas IS NOT NULL AS has_gas,
                latest_acute IS NOT NULL AS has_acute,
                count(*) AS units
            FROM encoding_unit GROUP BY ALL
            """,
            first=bucket == 0,
        )
        _event_gaps(con, bucket)
        _residual_evidence(con, bucket)
        for days in HORIZONS:
            _window_summaries(con, bucket, days)

    for name, keys in _KEYS.items():
        probabilities = (
            ()
            if name != "encoding_windows"
            else (
                "prior_prob_uniform_sum",
                "reported_prob_uniform_sum",
            )
        )
        _pool(con, name, keys, probabilities=probabilities)
    _fixed_denominator_bounds(con)
    for name in (*_KEYS, "encoding_bounds"):
        _export(con, output_dir, name, f"SELECT * FROM {name} ORDER BY ALL")
