# Mortality v3 companion failure cases

The encoding audit has independently frozen aggregate expectations. An aggregate can
pass when two patients' labels are exchanged, an original identifier is reconstructed
incorrectly, or a partial parent join drops a chart. Existing v2 tests qualify the
documented single calendar interpretation. This E2E attaches both scenarios and
their feasible union to each accepted original key and checks the installed reader.

The source and calendar examples are those of the encoding E2E, with one additional
patient J. J has a February 1, 2022 admission and reported December 2022, with no
gas. Both November and December are beyond both horizons. J contributes [0,0]
for a reason distinguishable from blank death data. Every full accepted encounter
has two rows in the independent oracle, one per inclusive time horizon. A's second
encounter exists only in FULL_DATA. Its March 1 measured gas constrains both of
its encounters under both variants. A is counted once in each patient denominator.

- At 60 days G and H include 21/31 and 1/30 feasible prior-month days.
  At 90 days they include 20/30 and 1/31 reported-month days. March 21 is
  day 60 for G; April 1 and May 1 are days 60 and 90 for H.
- With no verified survival on E's April 10 index, both cohorts retain E.
  March is before the index; April has 21 feasible post-index days out of 30.
  D's Jan 29 horizon includes 29 of 31 reported days. F's Apr 29 horizon
  includes 29 of 30. Registry/EHR agreement for D is one death, with mixed origin.
- B and C have gas on another encounter after both months. Their data remain
  unresolved with captured-death bounds [0,1]. An absent date or invalid source
  also receives [0,1], with different scenario states. An explicitly captured
  blank death field remains a separate [0,0] no-record state. The two interpretations
  have no prespecified mixture weights, so no combined probability can be assigned.
- Independent patient-level counts are 14 in each variant, with 14 encounter
  rows after exclusion and 15 before exclusion. Combined patient event bounds
  are [1,12] at 60 days and [3,12] at 90. A's second FULL_DATA encounter
  increases each event bound by one. The added J increases denominators only.
- Reordering an accepted parent, a partial join, another variant, a stale audit
  or validation pin, altered Parquet bytes, and stale source lineage exercise
  independent identity and population failures. Fresh joined rows must retain
  the parent's original fields, order, and repeated identifiers.
- Blank and invalid both have one emergency index on March 1, 2022 in each
  variant. Blank has a captured empty death field and bounds [0,0]. Invalid
  has a malformed token and bounds [0,1]. Exchange all their evidence and
  outcomes in both variants, keeping the original keys and updating file
  hashes. Every unkeyed audit stratum and every within-row calculation still
  agrees. The existing corrupt-state and first-index checks cannot detect this
  exchange. The validation CLI must reject it using fresh original-key source
  evidence and must not publish a receipt.
- The original unversioned receipt and report identify seven completed checks.
  Revision 2 must identify the additional keyed-source check in its report.
  The reader must reject a rehashed revision 2 receipt paired with the
  original check list, and must still open a separately pinned original pair.
