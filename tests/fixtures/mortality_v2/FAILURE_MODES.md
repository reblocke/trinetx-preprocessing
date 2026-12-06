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
