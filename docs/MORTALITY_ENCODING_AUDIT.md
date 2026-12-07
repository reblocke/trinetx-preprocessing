# Mortality encoding audit

`audit-mortality-encoding` compares two interpretations of a recorded death
month against evidence of survival in the same extract. Run it with the
authenticated source and accepted encounter configuration used for the
[mortality companion](MORTALITY_V2_CONTRACT.md).

```sh
uv run --locked trinetx-preprocessing audit-mortality-encoding \
  --config "$CFG" --output-dir "$RUN/encoding" --work-dir "$RUN/work"
```

Use a fresh external private output directory and disjoint external work
directory. Include the authenticated raw patient files for death-origin
comparisons. The output is an aggregate investigator report, accompanying
tables and a hash inventory. For encounter-keyed variables under these same rules, use the [mortality v3 companion](MORTALITY_V3.md).

## What the two intervals mean

For a value of April 2022, forward rounding puts the death between March 1
and March 31. The reported-month interpretation puts it between April 1 and
April 30. A measured arterial or venous PCO₂ on April 15 establishes survival
into April and allows death later on April 15. A measurement on May 1 would
contradict both interpretations if the records describe the same person on a
common calendar. A measurement on March 15 is compatible with either month.

The audit uses the recorded calendar day of a finite numeric arterial or
venous PCO₂ at any measured level, including temperature-adjusted arterial
PCO₂ in the source catalog. The index-gas comparison uses the same original
patient and encounter keys and the accepted index date. The longitudinal
comparison uses the patient's latest qualifying measurement over all captured
history, selected before reference to the recorded death month. Repeated
measurements within a day contribute one survival day. A valid gas can
constrain timing at a different accepted encounter for the same patient.

The primary patient analysis uses each patient's earliest dated accepted
index within each variant. The secondary encounter analysis includes
repeated accepted encounters. Each variant has its own denominator. Use the
overall patient table to count people. Patients can contribute encounters in
several settings and can occur in both variants.

## Reading the results

The signed calendar-month gap is reported death month minus clinical event
month. Zero identifies a patient alive during the reported month. A negative
value identifies a clinical event later than either candidate month. A
positive value leaves both encodings compatible with that event. Source
provenance, setting, length of the negative tail, and repeated gas days on
distinct encounters help assess competing explanations. A month convention,
a calendar mismatch and an incorrect death linkage can produce similar
patterns in individual records.

For a 60- or 90-day comparison, day zero and the horizon day are included.
Each candidate month supplies a range of feasible death days after crediting
survival evidence. A window containing the entire range gives a definite
captured death. Partial overlap gives a possible captured death. Disjoint
ranges can place death before index or after the horizon. When both
conventions remain feasible, the combined bounds cover both possibilities.
When only one survives, its range supplies the bounds. Contradictory and
unavailable records stay visible on the same denominator. A blank available
death field describes capture in the extract. Estimating mortality risk from
that field would require additional follow-up assumptions.

## Aggregate files

| File | Question it answers |
| --- | --- |
| `encoding_coverage.csv` | How many patients or encounters have a valid death month, a gas linked at index, a gas elsewhere, or a verified acute encounter? |
| `encoding_gaps.csv` | In which calendar month did the index, linked index gas, latest measured gas or latest verified acute encounter occur relative to the reported month? Includes rows for missing clinical dates and comparisons of origin within setting. |
| `encoding_days.csv` | How many days did the clinical observation precede or follow the end of each candidate death month? Positive values mean it occurred later. |
| `encoding_residuals.csv` | How far into the reported month did measured care extend, was it repeated, were later gas encounters linked, and was either candidate year earlier than the recorded birth year? |
| `encoding_windows.csv` | How many units had each paired timing classification and combined classification at day 60 or day 90? Separate uniform-within-month sums and their contributing counts allow conditional sensitivity calculations. |
| `encoding_bounds.csv` | At each horizon, how many records are definite, possible, outside the window, unresolved or without a recorded death under each interpretation? |
| `audit_manifest.json` | Which source, accepted encounter bundle, configuration, package, resource settings, raw-origin checks and output hashes define the run? |

The gas catalog comprises LOINC 2019-8 and 32771-8 for arterial PCO₂ and
2021-4 for venous PCO₂ in the current catalog. A complete source day must
agree with the canonical day. Explicitly derived results and unrecognized
derivation flag values are excluded. A blank derivation flag is accepted
for a dated numeric result. The manifest gives the number of candidate records
by eligibility reason. An HCO inpatient (`IMP`, `INPAT`, `INPATIENT`) or
emergency (`EMER`, `ED`, `EMERGENCY`) start also supplies survival evidence
when both encounter and start derivation flags are explicitly negative
(`F`, `FALSE`, `0`, `NO`, `N`). Case and surrounding spaces are ignored.
The encounter start must specify a full calendar day that agrees with the
canonical start. The parser accepts eight-digit dates, 14-digit compact
timestamps and complete year-first dates or timestamps recognized by DuckDB,
including `2022/02/28` and `2022-2-28`. In a quoted CSV timestamp, the time
may appear on the next line after the complete date. Exactly one observed day
must qualify for the original patient and encounter. A bare administrative index keeps
its date for the window comparison. Death wholly before such an index remains
distinguishable from death after the horizon in the paired table.

Death origin comes from the authenticated raw record carrying the valid death
month. The audit reports mixed and unavailable origin explicitly when present.
The patient row uses the earliest dated accepted index with original encounter
and index-event keys as tie breakers. Later measured days from the same
patient constrain every index, including measurements outside the accepted
encounter set.
