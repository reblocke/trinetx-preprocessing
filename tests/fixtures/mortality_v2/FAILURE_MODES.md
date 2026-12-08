# Independent mortality v2 E2E oracle

These invented patients, dates and fractions were specified before implementing the
endpoint. They exercise the public builder, validator, reader and audit. The
existing encounter and return E2Es exercise different anchors and have no oracle
for a forward-rounded month of death. This suite needs no isolated unit tests.

- Coercion can erase malformed and fractional words, invalid months, lost patient
  linkage or disagreeing months. Duplicate identical months do not conflict.
- Subtracting 30 days gives wrong month boundaries in January and leap years.
  Copying the legacy month, using admission/discharge, adding a day for alive
  evidence, or excluding day H changes outcomes.
- Administrative and derived activity can look postmortem. Confirmed clinical
  care and qualifying encounters instead impose a patient-wide constraint.
  Duplicated encounters or independent encounter draws can create two death
  dates. Key membership can drift when joining the variants.
- Classifying on upper date alone can turn pre-index deaths into in-window
  positives. A missing or unverified anchor, conflict, unobserved negative or
  unavailable source can silently turn into a zero.
- Unsupported cutoff dates, including a missing cutoff, cannot establish full
  window coverage. Retain only wholly observed definite positive intervals
  when a known cutoff precedes H. Alive on H does not prove survival past H.
- Repartitioning or reordering data can change classifications or select an
  arbitrary death record. Pin, parent, schema, integrity, and overwrite failures
  must be rejected. Opening a companion must preserve prior artifacts and the
  legacy encounter reader and must carry nullable flags through Parquet.
- The baseline is the independent frozen rows, with slash-separated rational
  probabilities. A blank expected bound represents a NULL. One shared draw for
  the repeated patient is 2022-03-25. Its two 60-day indicators are 0 and 1.

## Verified encounter source encodings

The original index fixtures use ISO dates, IMP and F. They miss valid compact
timestamps, acute-setting aliases and other explicit negative flag spellings.
They also cannot distinguish an explicitly negative flag from a missing or
unknown encounter or start flag. In the additional source cases a February 28
index and a reported March death leave exactly one feasible February death
day when the index is verified. An unverified index leaves the death interval
crossing the index date and the window unresolved. A February index on day
one separately checks that a partial month cannot supply an observed day.

A parser requiring two-digit, hyphen-separated month and day fields can
discard complete encounter days that the canonical source parsed. The earlier
cases miss both slash-separated dates and unpadded months. For each spelling
of February 28, the original patient and encounter must have a verified index
and a definite in-window death on February 28.

A quoted CSV timestamp can contain a line break between its date and time.
The single-line fixtures miss a parser that accepts February 28 with a space
but discards the same encounter with a newline. The multiline case must
verify February 28 and yield a definite in-window death. The partial-month
case must still leave the index unverified.

## Bounded patient aggregation and reporting

A private audit exhausted its 2 GiB DuckDB budget during the ordered per-patient
death-record aggregation before producing a report. Output file partitioning
alone cannot bound this operation. The 33-row synthetic oracle checks endpoint
values but cannot expose growth with patient count or biased averaging of
different-sized patient buckets.

The independent stress fixture expands five invented families per replicate.
All five have qualifying indices. P has one March death interval and two windows
with probabilities 21/31 and 1. Q has two contradictory indices and a single
patient-wide conflict, including when the later key is absent from AFTER_EXCLUSION.
N is a linked no-record proxy, D has a definite February death, and X has a
malformed source token. Keep exactly seven FULL_DATA and six AFTER_EXCLUSION
encounters per replicate. P and Q each appear once in emergency and inpatient
in FULL_DATA. Only Q's inpatient index drops in AFTER_EXCLUSION. N is emergency,
and D and X are inpatient. Only D is legacy-positive. A Q conflict contributes
[0,1] only in the uncertainty scenario and never has an imputed probability.

The hand-calculated 60-day fixed-denominator expectations are in
`stress_oracle.csv`. Encounters and unique patients scale by the number of
replicates. Risk/probability entries stay fixed. Compare every aggregate table
with 1 vs multiple patient shards, including empty buckets, nullable sums and
group contrasts. Unequal bucket populations must not turn pooled risks into a
mean of bucket means. The E2E uses explicit low memory and retains commands,
source and fixture hashes, resource configuration, reports and immutable pins.
Only an actual completed governed audit can establish feasibility at its scale.
