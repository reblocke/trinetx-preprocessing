"""Private aggregate reconciliation from disjoint patient partitions."""

from __future__ import annotations

import math
from pathlib import Path

import duckdb

from .outcomes import HORIZONS

# Every feasible death interval is contained within a single calendar month.
# These units exactly represent every within-month discrete probability.
_DAY_UNITS = math.lcm(*range(1, 32))


def _export(con: duckdb.DuckDBPyConnection, directory: Path, stem: str, sql: str):
    target = directory / f"{stem}.csv"
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    con.sql(sql).to_csv(str(target), header=True)
    target.chmod(0o600)


def _partial(con, name, sql, *, first):
    command = (
        f"CREATE OR REPLACE TEMP TABLE {name}_partials AS "
        if first
        else f"INSERT INTO {name}_partials BY NAME "
    )
    con.execute(command + sql)


def _pool(con, name, keys, *, minimum=(), maximum=(), probabilities=()):
    """Pool small per-bucket groups; each patient occurs in exactly one bucket."""
    columns = con.execute(f"DESCRIBE {name}_partials").fetchall()
    projection = list(keys)
    for col, *_ in columns:
        if col in keys:
            continue
        if col in minimum:
            expr = f"min({col})"
        elif col in maximum:
            expr = f"max({col})"
        elif col in probabilities:
            expr = f"sum({col}) / {_DAY_UNITS}"
        else:
            expr = f"sum({col})"
        projection.append(f"{expr} AS {col}")
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE {name} AS "
        f"SELECT {', '.join(projection)} FROM {name}_partials GROUP BY ALL"
    )


def _audit_bucket(con, bucket):
    # Aggregate origin sets only after restricting their inputs. Repeated raw
    # records for a patient stay in the same partition across both variants.
    horizon_columns = ", ".join(
        f"m.mortality_v2_{h}d_{suffix}"
        for h in HORIZONS
        for suffix in (
            "state",
            "coverage",
            "lower",
            "upper",
            "prob_uniform",
            "midpoint",
        )
    )
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE report_index_data AS
        WITH origin AS (
            SELECT patient_id, string_agg(DISTINCT source_id, ',' ORDER BY source_id)
                AS source_id FROM mortality_routed_death_records
            WHERE mortality_bucket={bucket} GROUP BY patient_id
        ), raw_origin AS (
            SELECT patient_id, to_json(list(DISTINCT raw_origin ORDER BY raw_origin))
                ::VARCHAR AS audit_raw_death_source
            FROM report_raw_origin WHERE mortality_bucket={bucket} GROUP BY patient_id
        )
        SELECT i.* EXCLUDE (mortality_bucket), o.source_id, a.audit_raw_death_source,
            m.mortality_v2_death_source AS death_source,
            m.mortality_v2_death_record_state AS record_state,
            m.mortality_v2_death_date_lower AS b, m.mortality_v2_death_date_upper AS u,
            m.mortality_v2_chronology_conflict AS conflict,
            {horizon_columns}
        FROM (SELECT * FROM mortality_routed_indices WHERE mortality_bucket={bucket}) i
        JOIN (SELECT * FROM mortality_routed_encounters
              WHERE mortality_bucket={bucket}) m
          USING (variant,patient_id,index_event_id,encounter_id)
        LEFT JOIN origin o ON i.patient_id=o.patient_id
        LEFT JOIN raw_origin a ON i.patient_id=a.patient_id
        """
    )
    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW report_patients AS
        SELECT patient_id, mortality_v2_death_date_lower_raw AS l,
            mortality_v2_death_date_upper_raw AS u,
            mortality_v2_latest_candidate_date AS candidate_date,
            mortality_v2_last_independent_alive_date AS clinical_date,
            mortality_v2_last_verified_index_date AS verified_date,
            mortality_v2_death_source AS death_source,
            mortality_v2_death_record_state AS death_record_state,
            mortality_v2_distinct_valid_months AS distinct_valid_months,
            mortality_v2_malformed_record_count AS malformed_record_count,
            mortality_v2_empty_record_count AS empty_record_count,
            mortality_v2_death_record_count AS death_record_count,
            mortality_v2_distinct_source_records AS distinct_source_records,
            mortality_v2_verified_contradiction AS verified_contradiction,
            mortality_v2_candidate_contradiction AS candidate_contradiction,
            mortality_v2_last_independent_alive_domain AS last_independent_alive_domain
        FROM mortality_routed_patients WHERE mortality_bucket={bucket}
    """)


def _patient_summaries(con, bucket):
    first = bucket == 0
    _partial(
        con,
        "source_chronology",
        """
        SELECT i.variant, i.setting, strftime(i.index_date,'%Y-%m') AS index_month,
            strftime(p.u+1,'%Y-%m') AS reported_month,
            p.death_source,p.death_record_state,i.index_verified,
            p.candidate_date>p.u AS candidate_after_interval,
            p.clinical_date>p.u AS clinical_after,p.verified_date>p.u AS index_after,
            CASE WHEN p.u<i.index_date THEN 'before' WHEN p.l>i.index_date THEN 'after'
                 WHEN i.index_date IS NOT NULL AND p.u IS NOT NULL THEN 'overlap'
                 END AS inferred_month_vs_index,
            count(*) AS encounters,count(DISTINCT i.patient_id) AS patients
        FROM report_index_data i JOIN report_patients p USING(patient_id)
        GROUP BY ALL
    """,
        first=first,
    )
    _partial(
        con,
        "patient_evidence",
        """
        WITH repeated AS (
            SELECT variant,patient_id,count(*) AS n FROM report_index_data GROUP BY ALL
        )
        SELECT r.variant,r.n>1 AS repeated,p.death_record_state,
            p.distinct_valid_months,p.malformed_record_count,p.empty_record_count,
            p.death_record_count,p.distinct_source_records,
            p.verified_contradiction,p.candidate_contradiction,
            p.last_independent_alive_domain,count(*) AS patients,sum(r.n) AS encounters
        FROM repeated r JOIN report_patients p USING(patient_id) GROUP BY ALL
    """,
        first=first,
    )
    _partial(
        con,
        "clinical_date_coverage",
        f"""
        WITH patients AS (
            SELECT DISTINCT variant,patient_id FROM report_index_data
        ), eligible AS (
            SELECT variant,count(*) AS eligible_patients FROM patients GROUP BY variant
        ), by_patient AS (
            SELECT patient_id,domain,credible,min(event_date) AS first_date,
                max(event_date) AS last_date
            FROM mortality_routed_activity WHERE mortality_bucket={bucket} GROUP BY ALL
        ), with_dates AS (
            SELECT p.variant,b.domain,b.credible,count(b.last_date) AS available,
                min(b.first_date) AS earliest_staged_date,
                max(b.last_date) AS latest_staged_date
            FROM patients p JOIN by_patient b USING(patient_id) GROUP BY ALL
        )
        SELECT e.variant,d.domain,d.credible,e.eligible_patients,
            coalesce(w.available,0) AS patients_with_dates,
            e.eligible_patients-coalesce(w.available,0) AS patients_without_dates,
            w.earliest_staged_date,w.latest_staged_date
        FROM eligible e CROSS JOIN report_domains d
        LEFT JOIN with_dates w ON w.variant=e.variant AND w.domain=d.domain
            AND w.credible=d.credible
    """,
        first=first,
    )


def _window(con, days):
    prefix = f"mortality_v2_{days}d_"
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE report_window AS
        SELECT variant,patient_id,{days} AS days,setting,gas_modality,co2_category,
            strftime(index_date,'%Y-%m') AS index_month, source_id,
            audit_raw_death_source,death_source,record_state,conflict,
            index_date+{days} AS horizon_day,
            CASE WHEN NOT legacy_record_present THEN 0
                 ELSE (legacy_death_date<=horizon_day)::INTEGER END AS legacy,
            {prefix}state AS state,{prefix}coverage AS coverage,
            {prefix}lower AS lo,{prefix}upper AS hi,{prefix}midpoint AS midpoint,
            round({prefix}prob_uniform*{_DAY_UNITS})::BIGINT AS uniform_units,
            CASE WHEN index_date IS NULL OR conflict THEN 'unresolved'
                 WHEN record_state='no_record' THEN 'no_record'
                 WHEN b IS NULL THEN 'unresolved'
                 WHEN u<=horizon_day THEN 'definite'
                 WHEN b>horizon_day THEN 'after' ELSE 'possible' END AS captured_timing,
            CASE WHEN captured_timing='definite' THEN {_DAY_UNITS}::BIGINT
                 WHEN captured_timing IN ('no_record','after') THEN 0
                 WHEN captured_timing='possible' THEN
                      ({_DAY_UNITS}//(u-b+1))*(horizon_day-b+1)
                 END AS captured_units,
            CASE WHEN captured_timing='possible' THEN
                     (b+((u-b)//2)::INTEGER<=horizon_day)::INTEGER
                 WHEN captured_timing<>'unresolved' THEN
                     (captured_timing='definite')::INTEGER END AS timing_midpoint
        FROM report_index_data
    """)


def _window_summaries(con, days, bucket):
    first = bucket == 0 and days == HORIZONS[0]
    _partial(
        con,
        "legacy_v2_reconciliation",
        """
        SELECT variant, days, coverage, legacy, record_state, state, captured_timing,
            setting, gas_modality, co2_category, source_id, audit_raw_death_source,
            index_month, count(*) AS encounters, count(DISTINCT patient_id) AS patients,
            count(lo) AS evaluable,sum(lo) AS definite,sum(hi) AS possible_or_definite,
            sum(uniform_units) AS uniform_expected_events,
            sum(midpoint) AS midpoint_events,
            sum(captured_units) AS captured_uniform_events_ignoring_coverage,
            sum(timing_midpoint) AS captured_midpoint_events_ignoring_coverage
        FROM report_window GROUP BY ALL
    """,
        first=first,
    )
    _partial(
        con,
        "scenario_totals",
        """
        WITH strata AS (
            SELECT w.*,s.dimension,s.stratum FROM report_window w,
                LATERAL (VALUES ('overall','all'),('setting',setting),
                    ('gas_modality',gas_modality),('co2_category',co2_category),
                    ('source_id',source_id),('death_source',death_source),
                    ('raw_death_source',audit_raw_death_source),
                    ('index_month',index_month)) AS s(dimension,stratum)
            WHERE s.stratum IS NOT NULL
        ), scenarios AS (
            SELECT *,lo IS NOT NULL OR
                (s.with_conflicts AND conflict AND coverage='complete') AS included,
                s.scenario FROM strata,(VALUES ('conflicts_excluded',false),
                ('conflicts_uncertain',true)) AS s(scenario,with_conflicts)
        )
        SELECT variant,days,dimension,stratum,scenario,count(*) AS encounters,
            count(DISTINCT patient_id) AS unique_patients,
            count(*) FILTER (WHERE included) AS denominator,
            count(DISTINCT patient_id) FILTER (WHERE included) AS included_patients,
            count(*) FILTER (WHERE conflict) AS conflict_encounters,
            count(*) FILTER (WHERE coverage<>'complete')
                AS horizon_incomplete_or_unknown,
            sum(coalesce(lo,0)) FILTER (WHERE included) AS lower_n,
            sum(coalesce(hi,1)) FILTER (WHERE included) AS upper_n,
            sum(uniform_units) FILTER (WHERE included) AS total_units,
            count(uniform_units) FILTER (WHERE included) AS uniform_n,
            sum(midpoint) FILTER (WHERE included) AS midpoint_sum,
            count(midpoint) FILTER (WHERE included) AS midpoint_n,
            sum(legacy) FILTER (WHERE included) AS legacy_sum,
            count(legacy) FILTER (WHERE included) AS legacy_n
        FROM scenarios GROUP BY ALL
    """,
        first=first,
    )
    if days == 60:
        _partial(
            con,
            "mortality_report_summary",
            """
            SELECT variant,count(*) AS encounters,
                count(DISTINCT patient_id) AS patients,
                count(lo) AS evaluable,count(*) FILTER (WHERE conflict) AS conflicts,
                count(DISTINCT patient_id) FILTER (WHERE conflict) AS conflict_patients,
                count(*) FILTER (WHERE coverage='unknown') AS unknown,
                count(*) FILTER (WHERE captured_timing='definite') AS definite,
                count(*) FILTER (WHERE captured_timing='possible') AS possible,
                sum(legacy) AS legacy
            FROM report_window GROUP BY variant
        """,
            first=bucket == 0,
        )


def write_reconciliation(
    con: duckdb.DuckDBPyConnection, output: Path, *, partitions: int
) -> None:
    """Pool exact patient-disjoint summaries into protected aggregate report files."""
    if type(partitions) is not int or partitions < 1:
        raise ValueError("Mortality report needs a positive partition count")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE report_raw_origin AS
        SELECT *,hash(patient_id)%{partitions} AS mortality_bucket
        FROM mortality_audit_origin_records ORDER BY mortality_bucket
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE report_domains AS
        SELECT DISTINCT domain,credible FROM mortality_routed_activity
        UNION SELECT 'encounter_flow',false UNION SELECT 'lab_result_recorded',false
        UNION SELECT 'vital_recorded',false UNION SELECT 'encounter_start',false
        UNION SELECT 'observed_encounter_start',true
    """)
    for bucket in range(partitions):
        _audit_bucket(con, bucket)
        _patient_summaries(con, bucket)
        for days in HORIZONS:
            _window(con, days)
            _window_summaries(con, days, bucket)

    _pool(
        con,
        "legacy_v2_reconciliation",
        (
            "variant",
            "days",
            "coverage",
            "legacy",
            "record_state",
            "state",
            "captured_timing",
            "setting",
            "gas_modality",
            "co2_category",
            "source_id",
            "audit_raw_death_source",
            "index_month",
        ),
        probabilities=(
            "uniform_expected_events",
            "captured_uniform_events_ignoring_coverage",
        ),
    )
    _pool(
        con,
        "source_chronology",
        (
            "variant",
            "setting",
            "index_month",
            "reported_month",
            "death_source",
            "death_record_state",
            "index_verified",
            "candidate_after_interval",
            "clinical_after",
            "index_after",
            "inferred_month_vs_index",
        ),
    )
    _pool(
        con,
        "patient_evidence",
        (
            "variant",
            "repeated",
            "death_record_state",
            "distinct_valid_months",
            "malformed_record_count",
            "empty_record_count",
            "death_record_count",
            "distinct_source_records",
            "verified_contradiction",
            "candidate_contradiction",
            "last_independent_alive_domain",
        ),
    )
    _pool(
        con,
        "clinical_date_coverage",
        ("variant", "domain", "credible"),
        minimum=("earliest_staged_date",),
        maximum=("latest_staged_date",),
    )
    _pool(
        con, "scenario_totals", ("variant", "days", "dimension", "stratum", "scenario")
    )
    _pool(con, "mortality_report_summary", ("variant",))
    for name in (
        "legacy_v2_reconciliation",
        "source_chronology",
        "patient_evidence",
        "clinical_date_coverage",
    ):
        _export(con, output, name, f"SELECT * FROM {name} ORDER BY ALL")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mortality_scenarios AS
        SELECT variant,days,dimension,stratum,scenario,encounters,unique_patients,
            denominator,included_patients,conflict_encounters,horizon_incomplete_or_unknown,
            lower_n/nullif(denominator,0) AS risk_lower,
            upper_n/nullif(denominator,0) AS risk_upper,
            CASE WHEN uniform_n=denominator THEN total_units /
                ({_DAY_UNITS}*nullif(denominator,0)) END AS uniform_mean,
            CASE WHEN midpoint_n=denominator THEN midpoint_sum /
                nullif(denominator,0) END AS midpoint_mean,
            legacy_sum/nullif(legacy_n,0) AS legacy_mean FROM scenario_totals
    """)
    _export(
        con,
        output,
        "fixed_denominator_scenarios",
        "SELECT * FROM mortality_scenarios ORDER BY ALL",
    )
    _export(
        con,
        output,
        "group_risk_differences",
        """
        SELECT a.variant,a.days,a.scenario,a.dimension,
               a.stratum AS group_a,b.stratum AS group_b,
               a.denominator AS denominator_a,b.denominator AS denominator_b,
               a.risk_lower-b.risk_upper AS opposite_extreme_lower,
               a.risk_upper-b.risk_lower AS opposite_extreme_upper,
               a.risk_lower-b.risk_lower AS both_lower,
               a.risk_upper-b.risk_upper AS both_upper,
               a.uniform_mean-b.uniform_mean AS uniform_difference,
               a.legacy_mean-b.legacy_mean AS legacy_difference
        FROM mortality_scenarios a JOIN mortality_scenarios b
          USING (variant,days,dimension,scenario)
        WHERE a.dimension IN ('gas_modality','co2_category','setting')
          AND a.stratum<b.stratum ORDER BY ALL
        """,
    )
    summary = con.execute(
        "SELECT * FROM mortality_report_summary ORDER BY variant"
    ).fetchall()
    report = output / "investigator_report.md"
    with report.open("x") as stream:
        stream.write(
            "# Private mortality v2 reconciliation\n\n"
            "The accepted qualifying-event day defines day zero. Counts below refer "
            "to each independent encounter variant. A patient can contribute multiple "
            "encounters and appear in both variants. The last three columns summarize "
            "recorded timing regardless of administrative coverage. Fixed-window risk "
            "uses evaluable encounters. Empty denominators have no estimate.\n\n"
            "| Variant | Encounters | Patients | Evaluable 60d | Conflict encounters | "
            "Conflict patients | Unknown coverage | Captured definite | Captured "
            "possible only | Legacy cases |\n"
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n"
        )
        for row in summary:
            stream.write("| " + " | ".join(map(str, row)) + " |\n")
        stream.write(
            "\nReview the accompanying tables for discordant source months, verified "
            "and candidate contradictions, evidence capture, and repeated encounters. "
            "Strata require an identified source in the authorized inputs. "
            "The sensitivity tables use fixed within-scenario denominators. The "
            "uniform estimate assumes equal probability on each feasible calendar day. "
            "Unresolved conflicts have no assigned midpoint or uniform probability. "
            "Bounds describe captured records. Unrecorded deaths remain unknown. "
            "Investigator adjudication and study-specific adoption are pending.\n"
        )
    report.chmod(0o600)
