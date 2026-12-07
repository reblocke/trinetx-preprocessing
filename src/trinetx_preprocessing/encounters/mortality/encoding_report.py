"""Investigator readout of the aggregate mortality encoding comparison."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

from ..builder import VARIANTS


def _rows(directory: Path, table: str):
    with (directory / f"encoding_{table}.csv").open(newline="") as stream:
        yield from csv.DictReader(stream)


def _share(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator:.1%}" if denominator else "—"


def _table(headers, rows):
    def line(values):
        return "| " + " | ".join(str(v).replace("|", r"\|") for v in values) + " |"

    return [line(headers), line(["---"] * len(headers)), *(line(r) for r in rows), ""]


def _timing_groups(out):
    groups = defaultdict(Counter)
    for row in _rows(out, "gaps"):
        if row["dimension"] not in ("overall", "death_origin"):
            continue
        gap = int(row["month_gap"]) if row["month_gap"] else None
        key = row["variant"], row["grain"], row["anchor_role"], row["dimension"]
        counts = groups[(*key, row["stratum"])]
        n = int(row["units"])
        if gap is None:
            counts["absent"] += n
        elif gap < 0:
            counts["later"] += n
            if gap <= -12:
                counts["year"] += n
            if gap <= -120:
                counts["decade"] += n
        elif gap == 0:
            counts["same"] += n
        else:
            counts["earlier"] += n
    return groups


def _timing_row(label, counts):
    total = sum(counts[name] for name in ("earlier", "same", "later", "absent"))
    return (
        label,
        f"{total:,}",
        f"{counts['absent']:,}",
        f"{counts['earlier']:,}",
        f"{counts['same']:,}",
        f"{counts['later']:,}",
        _share(counts["same"], counts["same"] + counts["later"]),
    )


def generate_report(out: Path) -> None:
    groups = _timing_groups(out)
    lines = [
        "# Private death-month encoding audit",
        "",
        "A measured arterial or venous PCO₂ supplies a day the patient was alive. "
        "Death can occur later that day. The tables compare the two calendar-month "
        "interpretations on the same accepted records.",
        "",
        "## Where the blood gas distinguishes the candidate months",
        "",
        "Each row counts unique patients with a valid recorded death month. "
        "The latest gas was selected across the patient's captured history. "
        "A gas during the reported month contradicts the preceding month alone. "
        "A later gas contradicts both. An earlier gas permits both.",
        "",
    ]
    headers = (
        "Population",
        "Valid death month",
        "No dated gas",
        "Gas earlier",
        "Gas in reported month",
        "Gas later",
        "Share of preceding-month conflicts explained by one month",
    )
    overall = [
        _timing_row(v, groups[v, "patient", "latest_gas", "overall", "all"])
        for v in VARIANTS
    ]
    lines += _table(headers, overall)
    primary = groups["AFTER_EXCLUSION", "patient", "latest_gas", "overall", "all"]
    conflicts = primary["same"] + primary["later"]
    if conflicts:
        share = _share(primary["same"], conflicts)
        lines += [
            f"Among the {conflicts:,} patients in AFTER_EXCLUSION whose latest gas "
            f"falls after the preceding month, {primary['same']:,} ({share}) were "
            f"alive during the reported month. The remaining {primary['later']:,} "
            "had a measured gas after the end of the reported month as well.",
            "",
        ]
    lines += ["### By recorded death origin", ""]
    source_rows = [
        _timing_row(f"{v} / {origin}", counts)
        for (v, grain, role, dimension, origin), counts in sorted(groups.items())
        if (grain, role, dimension) == ("patient", "latest_gas", "death_origin")
    ]
    lines += _table(headers, source_rows)
    lines += [
        "## The qualifying encounter",
        "",
        "The all-index comparison includes administrative and clinical anchors. "
        "The linked-gas comparison requires a measured PCO₂ on the accepted index "
        "day with the original patient and encounter keys. Repeated encounters "
        "count separately here. This table is restricted to valid recorded months.",
        "",
    ]
    index_rows = []
    for variant in VARIANTS:
        for role, label in (
            ("index", "All indices"),
            ("index_gas", "Linked index gas"),
        ):
            counts = groups[variant, "encounter", role, "overall", "all"]
            index_rows.append(_timing_row(f"{variant} / {label}", counts))
    lines += _table(
        (
            "Population",
            "Valid death month",
            "Anchor unavailable",
            "Anchor earlier",
            "Anchor in reported month",
            "Anchor later",
            "Share explained",
        ),
        index_rows,
    )

    residual = defaultdict(Counter)
    for row in _rows(out, "residuals"):
        if row["grain"] != "patient" or row["dimension"] != "overall":
            continue
        counts = residual[row["variant"]]
        n = int(row["units"])
        if row["gas_residual"] == "inside_reported_month":
            if int(row["gas_days_in_reported_month"]) >= 2:
                counts["repeated_in"] += n
        elif row["gas_residual"] == "after_reported_month":
            if int(row["gas_days_after_reported_month"]) >= 2:
                counts["repeated_after"] += n
            if int(row["linked_gas_encounters_after_month"]) >= 2:
                counts["encounters_after"] += n
            if row["reported_year_vs_birth"] == "precedes_birth_year":
                counts["birth_conflict"] += n
    lines += ["## Repeated gas evidence and persistent contradictions", ""]
    residual_rows = []
    for variant in VARIANTS:
        counts = residual[variant]
        timing = groups[variant, "patient", "latest_gas", "overall", "all"]
        residual_rows.append(
            (
                variant,
                *(
                    f"{n:,}"
                    for n in (
                        counts["repeated_in"],
                        timing["later"],
                        counts["repeated_after"],
                        counts["encounters_after"],
                        timing["year"],
                        timing["decade"],
                        counts["birth_conflict"],
                    )
                ),
            )
        )
    lines += _table(
        (
            "Variant",
            "Latest gas in reported month, ≥2 gas days in that month",
            "Any later gas",
            "≥2 later gas days",
            "≥2 linked later gas encounters",
            "Latest gas ≥12 calendar months later",
            "≥120 months later",
            "Later gas and reported year before birth year",
        ),
        residual_rows,
    )
    lines += [
        "## Timing through day 60 and day 90",
        "",
        "Day zero is the accepted index. A patient's primary index is the earliest "
        "dated accepted encounter in that variant. Exact-day clinical evidence "
        "narrows the candidate death interval. With either month allowed, the lower "
        "count includes deaths inside the window on every feasible date. The upper "
        "count also includes possible deaths and allows unresolved records to count "
        "as events. The empty available death field contributes zero to this "
        "captured-record measure. True mortality with incomplete capture requires "
        "additional evidence.",
        "",
    ]
    bounds_rows = []
    for row in _rows(out, "bounds"):
        if row["dimension"] != "overall" or row["convention"] != "either_month":
            continue
        n = int(row["denominator"])
        lo, hi = int(row["lower_events"]), int(row["upper_events"])
        bounds_rows.append(
            (
                row["variant"],
                row["grain"],
                row["horizon"],
                f"{n:,}",
                f"{lo:,}",
                f"{int(row['possible']):,}",
                f"{int(row['unresolved']):,}",
                f"{int(row['no_record']):,}",
                f"{hi:,}",
                f"{_share(lo, n)}–{_share(hi, n)}",
            )
        )
    lines += _table(
        (
            "Variant",
            "Unit",
            "Day",
            "Denominator",
            "Definite",
            "Possible on feasible dates",
            "Unresolved",
            "No recorded death",
            "Upper count",
            "Captured bounds",
        ),
        bounds_rows,
    )
    paired = defaultdict(Counter)
    missing = {"missing_index", "invalid_source", "no_record"}
    for row in _rows(out, "windows"):
        if row["dimension"] != "overall" or row["grain"] != "patient":
            continue
        prior, reported = row["prior_state"], row["reported_state"]
        if prior in missing or reported in missing:
            continue
        if prior == "contradiction":
            category = "neither" if reported == "contradiction" else "only_reported"
        elif reported == "contradiction":
            category = "only_prior"
        else:
            category = "agree" if prior == reported else "disagree"
        paired[row["variant"], row["horizon"]][category] += int(row["units"])
    lines += [
        "### Agreement between encodings",
        "",
        "Each row counts unique patients with a valid death month and a dated index. "
        "Agreement here means the same timing category, including the distinction "
        "between before index and after the horizon. A possible category can still "
        "cover different numbers of days under each convention.",
        "",
    ]
    lines += _table(
        (
            "Variant",
            "Day",
            "Both feasible, agree",
            "Both feasible, differ",
            "Only preceding month feasible",
            "Only reported month feasible",
            "Neither feasible",
        ),
        [
            (
                v,
                h,
                *(
                    f"{counts[k]:,}"
                    for k in (
                        "agree",
                        "disagree",
                        "only_prior",
                        "only_reported",
                        "neither",
                    )
                ),
            )
            for (v, h), counts in sorted(paired.items())
        ],
    )
    lines.extend(
        [
            "## Interpretation",
            "",
            "Survival into the reported month directly challenges universal "
            "preceding-month encoding on a shared calendar. Death during the reported "
            "month remains possible for these patients. A later allowable month will "
            "always resolve some conflicts mechanically. Without an independent "
            "terminal date, compatible records cannot establish which convention "
            "was used. Clinical activity after both months requires an additional "
            "explanation, such as a mortality linkage or calendar discrepancy.",
            "",
            "The CSV tables give signed day and month offsets, raw death-origin "
            "strata, setting and calendar breakdowns, repeated gas days and the paired "
            "states under each convention. Within-month uniform probability columns "
            "apply separately to each convention. The audit assigns no probability "
            "to the choice of convention.",
            "",
        ]
    )
    (out / "investigator_report.md").write_text("\n".join(lines), encoding="utf-8")
