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
tables and a hash inventory. The audit exports no patient or encounter keys.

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
