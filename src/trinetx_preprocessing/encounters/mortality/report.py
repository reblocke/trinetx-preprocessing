"""Private aggregate reconciliation. All identifiers stay inside query execution."""

from __future__ import annotations

from pathlib import Path

import duckdb

from .outcomes import HORIZONS


def _export(con: duckdb.DuckDBPyConnection, directory: Path, stem: str, sql: str):
    target = directory / f"{stem}.csv"
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    con.sql(sql).to_csv(str(target), header=True)
    target.chmod(0o600)


def _audit_windows(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("""
        CREATE OR REPLACE TEMP TABLE mortality_audit_origins AS
        SELECT patient_id, string_agg(DISTINCT source_id, ',' ORDER BY source_id)
            AS source_id FROM mortality_death_records GROUP BY patient_id
        """)
    selects = []
    for days in HORIZONS:
        prefix = f"m.mortality_v2_{days}d_"
        selects.append(f"""
            SELECT i.variant, i.patient_id, i.index_event_id, {days} AS days,
                i.setting, i.gas_modality, i.co2_category, i.index_date,
                o.source_id, a.audit_raw_death_source,
                m.mortality_v2_death_source AS death_source,
                m.mortality_v2_death_record_state AS record_state,
                i.index_date + {days} AS horizon_day,
                CASE WHEN NOT i.legacy_record_present THEN 0
                     ELSE (i.legacy_death_date <= horizon_day)::INTEGER END AS legacy,
                {prefix}state AS state, {prefix}coverage AS coverage,
                {prefix}lower AS lo, {prefix}upper AS hi,
                {prefix}prob_uniform AS probability, {prefix}midpoint AS midpoint,
                m.mortality_v2_death_date_lower AS b,
                m.mortality_v2_death_date_upper AS u,
                m.mortality_v2_chronology_conflict AS conflict,
                CASE WHEN i.index_date IS NULL OR conflict THEN 'unresolved'
                     WHEN record_state='no_record' THEN 'no_record'
                     WHEN b IS NULL THEN 'unresolved'
                     WHEN u <= horizon_day THEN 'definite'
                     WHEN b > horizon_day THEN 'after'
                     ELSE 'possible' END AS captured_timing,
                CASE WHEN captured_timing='definite' THEN 1.0
                     WHEN captured_timing IN ('no_record','after') THEN 0.0
                     WHEN captured_timing='possible'
                         THEN (horizon_day-b+1)::DOUBLE/(u-b+1) END AS timing_mean,
                CASE WHEN captured_timing='possible' THEN
                         (b+((u-b)//2)::INTEGER<=horizon_day)::INTEGER
                     WHEN captured_timing<>'unresolved' THEN
                         (captured_timing='definite')::INTEGER END AS timing_midpoint
            FROM mortality_indices i JOIN mortality_encounters m
              USING (variant,patient_id,index_event_id,encounter_id)
            LEFT JOIN mortality_audit_origins o ON i.patient_id=o.patient_id
            LEFT JOIN mortality_audit_death_origin a ON i.patient_id=a.patient_id
        """)
    con.execute(
        "CREATE OR REPLACE TEMP TABLE mortality_audit_windows AS "
        + " UNION ALL ".join(selects)
    )


def write_reconciliation(con: duckdb.DuckDBPyConnection, output: Path) -> None:
    """Write protected aggregate tables into the caller's newly claimed directory."""
    _audit_windows(con)
    _export(
        con,
        output,
        "legacy_v2_reconciliation",
        """
        SELECT variant, days, coverage, legacy, record_state, state, captured_timing,
               setting, gas_modality, co2_category, source_id, audit_raw_death_source,
               strftime(index_date,'%Y-%m') AS index_month,
               count(*) AS encounters, count(DISTINCT patient_id) AS patients,
               count(lo) AS evaluable, sum(lo) AS definite,
               sum(hi) AS possible_or_definite,
               sum(probability) AS uniform_expected_events,
               sum(midpoint) AS midpoint_events,
               sum(timing_mean) AS captured_uniform_events_ignoring_coverage,
               sum(timing_midpoint) AS captured_midpoint_events_ignoring_coverage
        FROM mortality_audit_windows GROUP BY ALL ORDER BY ALL
        """,
    )
    _export(
        con,
        output,
        "source_chronology",
        """
        SELECT i.variant, i.setting, strftime(i.index_date,'%Y-%m') AS index_month,
            strftime(p.death_date_upper_raw+1,'%Y-%m') AS reported_month,
            p.death_source, p.death_record_state, i.index_verified,
            p.latest_candidate_date > p.death_date_upper_raw
                AS candidate_after_interval,
            p.last_independent_alive_date > p.death_date_upper_raw AS clinical_after,
            p.last_verified_index_date > p.death_date_upper_raw AS index_after,
            CASE WHEN p.death_date_upper_raw < i.index_date THEN 'before'
                 WHEN p.death_date_lower_raw > i.index_date THEN 'after'
                 WHEN i.index_date IS NOT NULL AND p.death_date_upper_raw IS NOT NULL
                    THEN 'overlap' END AS inferred_month_vs_index,
            count(*) AS encounters, count(DISTINCT i.patient_id) AS patients
        FROM mortality_indices i JOIN mortality_patient_base p USING (patient_id)
        GROUP BY ALL ORDER BY ALL
        """,
    )
    _export(
        con,
        output,
        "patient_evidence",
        """
        WITH repeated AS (
            SELECT variant, patient_id, count(*) AS n
            FROM mortality_indices GROUP BY ALL
        )
        SELECT r.variant, r.n>1 AS repeated, p.death_record_state,
               p.distinct_valid_months, p.malformed_record_count, p.empty_record_count,
               p.death_record_count, p.distinct_source_records,
               p.verified_contradiction, p.candidate_contradiction,
               p.last_independent_alive_domain, count(*) AS patients,
               sum(r.n) AS encounters
        FROM repeated r JOIN mortality_patient_base p USING (patient_id)
        GROUP BY ALL ORDER BY ALL
        """,
    )
    _export(
        con,
        output,
        "clinical_date_coverage",
        """
        WITH domains AS (
            SELECT DISTINCT domain, credible FROM mortality_activity
            UNION SELECT 'encounter_flow', false
            UNION SELECT 'lab_result_recorded', false
            UNION SELECT 'vital_recorded', false
            UNION SELECT 'encounter_start', false
            UNION SELECT 'observed_encounter_start', true
        ), by_patient AS (
            SELECT patient_id, domain, credible, min(event_date) AS first_staged_date,
                   max(event_date) AS last_staged_date
            FROM mortality_activity GROUP BY ALL
        ), patients AS (
            SELECT DISTINCT variant, patient_id FROM mortality_indices
        )
        SELECT p.variant, d.domain, d.credible, count(*) AS eligible_patients,
               count(b.last_staged_date) AS patients_with_dates,
               count(*)-count(b.last_staged_date) AS patients_without_dates,
               min(b.first_staged_date) AS earliest_staged_date,
               max(b.last_staged_date) AS latest_staged_date
        FROM patients p CROSS JOIN domains d
        LEFT JOIN by_patient b ON b.patient_id=p.patient_id
             AND b.domain=d.domain AND b.credible=d.credible
        GROUP BY ALL ORDER BY ALL
        """,
    )
    # All scenario columns on a row use the same encounter denominator.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE mortality_scenarios AS
        WITH strata AS (
            SELECT w.*, s.dimension, s.stratum FROM mortality_audit_windows w,
                LATERAL (VALUES ('overall','all'),('setting',setting),
                                ('gas_modality',gas_modality),
                                ('co2_category',co2_category),('source_id',source_id),
                                ('death_source',death_source),
                                ('raw_death_source',audit_raw_death_source),
                                ('index_month',strftime(index_date,'%Y-%m')))
                    AS s(dimension,stratum)
            WHERE s.stratum IS NOT NULL
        ), scenarios AS (
            SELECT *, lo IS NOT NULL OR
                      (s.with_conflicts AND conflict AND coverage='complete')
                      AS included, s.scenario
            FROM strata, (VALUES ('conflicts_excluded',false),
                                 ('conflicts_uncertain',true))
                    AS s(scenario,with_conflicts)
        )
        SELECT variant, days, dimension, stratum, scenario, count(*) AS encounters,
            count(DISTINCT patient_id) AS unique_patients,
            count(*) FILTER (WHERE included) AS denominator,
            count(DISTINCT patient_id) FILTER (WHERE included) AS included_patients,
            count(*) FILTER (WHERE conflict) AS conflict_encounters,
            count(*) FILTER (WHERE coverage<>'complete')
                AS horizon_incomplete_or_unknown,
            avg(coalesce(lo,0)) FILTER (WHERE included) AS risk_lower,
            avg(coalesce(hi,1)) FILTER (WHERE included) AS risk_upper,
            CASE WHEN count(*) FILTER (WHERE included AND probability IS NULL)=0
                 THEN avg(probability) FILTER (WHERE included) END AS uniform_mean,
            CASE WHEN count(*) FILTER (WHERE included AND midpoint IS NULL)=0
                 THEN avg(midpoint) FILTER (WHERE included) END AS midpoint_mean,
            avg(legacy) FILTER (WHERE included) AS legacy_mean
        FROM scenarios GROUP BY ALL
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
    summary = con.execute("""
        SELECT variant,count(*),count(DISTINCT patient_id),count(lo),
               count(*) FILTER (WHERE conflict),
               count(DISTINCT patient_id) FILTER (WHERE conflict),
               count(*) FILTER (WHERE coverage='unknown'),
               count(*) FILTER (WHERE captured_timing='definite'),
               count(*) FILTER (WHERE captured_timing='possible'),
               sum(legacy)
        FROM mortality_audit_windows WHERE days=60 GROUP BY variant ORDER BY variant
        """).fetchall()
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
