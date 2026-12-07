# Encoding comparison oracle

The existing mortality v2 verification exercises a single interpretation of an
encoded month. Its exact-key oracles cannot detect accidental exchange of
month conventions, changing patients between scenarios, or use of gas dates as
exact death dates. These examples are hand calculations for the paired audit.

- A June 20 qualifying gas and reported June are impossible under the May
  interpretation. Under June, feasible days June 20–30 are all within 60 and
  90 days. A June 30 gas and June report allow June 30 death. A July 1 gas
  contradicts both May and June, irrespective of the accepted index.
- A January 20, 2022 gas and reported April yield March for the prior-month
  scenario and April for the reported-month scenario. March 21 is day 60.
  The March interval is possible with probability 21/31, while April is
  wholly later. Day 90 is April 20; March is definite and April possible
  with probability 20/30. The two bounds over either convention are [0,1]
  at both horizons. The model for combining conventions has no assigned
  mixing weights.
- A patient with two accepted encounters contributes one primary observation
  in that variant. Select the earliest dated accepted index, using original
  keys to break ties regardless of month, gas or outcome. The encounter
  view includes both rows and each variant independently preserves its keys.
- Later measurements in another or unlinked encounter constrain the single
  patient interval across all indices. Duplicated measurements and dual gas
  modalities on one calendar day yield one survival day. A lone blood-gas
  patient-day after both candidate months rules out both conventions without
  establishing when death occurred. Distinguish a second later measurement
  within one encounter from measurements on distinct encounters.
- An absent gas date cannot give a signed month gap. A blank death field is
  a no-record category; a malformed death month is unresolved and remains in
  the fixed denominator. Never multiply record counts when grouping source
  origins or summing independent patient buckets.
