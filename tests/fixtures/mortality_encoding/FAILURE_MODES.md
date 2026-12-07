# Independent death-month encoding diagnostic cases

These are invented calendar examples. The existing mortality E2E authenticates
the following-month outcome policy. It does not compare two conventions on the
same records or verify patient counts and longitudinal gas evidence.

- The signed month gap is reported month minus event month. The signed day
  columns are event day minus the last possible death day. A zero day gap is
  compatible. Reversing the subtraction or using fixed 30-day offsets changes
  the leap-February, year rollover, end-of-month, and March 1 examples.
- A VBG on March 1 is later than the inferred February end but inside March.
  Patient A's two accepted encounter rows describe a single death month. Its
  second index belongs only to FULL_DATA. The latest *captured* patient gas,
  including a gas on an encounter outside a variant, can still occur on March 1.
- Patient B also has a captured February 1 ABG on a nonindex encounter.
  February 1 is 32 days after December 31 and one day after January 31.
  Counting only gases linked to accepted encounters would lose this residual.
  Patient C has an additional distinct April 1 gas encounter, outside both
  hypotheses. Its gas is 91 and 60 days after the two interval ends.
- Duplicate source gas rows and overlapping catalogue membership may increase
  source-row counts; they must not create extra days, patients or encounters.
  A day with both ABG and VBG cannot silently become two distinct patients.
- An unspecified blood gas, nonnumeric PCO2, non-PCO2 lab, derived result,
  or diagnosis can look like another postmortem observation. Keep their
  evidence roles distinguishable. A future candidate-only date cannot silently
  replace the latest qualifying measured gas. Missing gas is distinct from
  a clinically compatible observation. Later nonindex care must remain visible.
- A repeated agreeing death token with two origins (D) has one patient interval
  and a mixed origin. Unknown raw source stays unknown. Invalid or absent
  death records remain in the source inventory; subtraction is unavailable.
- Same-month cases are mechanically reconciled by moving the assumed month
  later. A negative tail persists even when using the reported month.
  The diagnostic cannot establish either convention from contradiction counts.
- Different hash bucket counts, accepted-parent order, or output reuse must
  never change counts or permit overwriting retained evidence. The private
  reporting surface cannot expose original patient, encounter, or source row IDs.
- In the supplementary horizon oracle each patient has a single measured gas
  on the index. The intervals for G are March 1–31 and April 1–30. The
  60th and 90th day after January 20 are March 21 and April 20. H's January
  31 index puts day 60 on April 1 and day 90 on May 1. Dropping an inclusive
  endpoint converts an uncertain death into a zero; equating the reported
  month with an exact death day can turn uncertainty into a one. The union
  allows either month without assigning a probability to either convention.
