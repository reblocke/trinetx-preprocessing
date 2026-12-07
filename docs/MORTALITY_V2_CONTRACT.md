# Mortality v2 companion, contract 1.0

This opt-in product describes the timing of a **recorded death** from the accepted qualifying clinical event. It emits one shared evidence row per original patient and one row per accepted encounter in each independent FULL_DATA and AFTER_EXCLUSION variant. The patient universe is the union of those variants. Preserve recurrent encounters, the original identifiers, and each variant's accepted anchor. No downstream study has adopted this endpoint through this contract. [Investigator decision and specification](https://github.com/reblocke/trinetx-preprocessing/issues/30)

## Source and evidence

The canonical capture writes the raw patient death-month token before numeric conversion. The CSV bridge formats the reported month, and the legacy cleaner calculates the offset to the first of that reported month. It also implements the historical censoring calculation. Reproduce those fields using their accepted release. The mortality companion reads the canonical patient token, and its index is the parent’s `encounter_anchor_date`, inherited from `qualify_date`. Admission and discharge can occur on different days.

This companion applies the documented forward-rounding convention. It interprets a reported month M as death during the **preceding** calendar month. The [encoding audit](MORTALITY_ENCODING_AUDIT.md) evaluates whether that interpretation fits the observed survival dates. To use both candidate months in a keyed outcome, see [mortality v3](MORTALITY_V3.md). Each nonempty token must be six ASCII digits, a calendar month with representable preceding dates, and within any source-supported limits supplied in the authenticated metadata. Blank and zero are source sentinels. Same-month duplicates retain one interval and all source records. Different valid months, invalid tokens and mixed valid/invalid records retain explicit states. Generic patient record origin cannot identify the source of death. [TriNetX data dictionary, July 2021, p. 8](https://www.stonybrookmedicine.edu/sites/default/files/TriNetX%20Research%20Data%20Dictionary%20-%20July%202021.pdf)

The default `conservative_observed_v1` policy uses a documented HCO emergency or inpatient start with explicit negative encounter and start derivation flags, concordant raw and parsed calendar dates, and an unambiguous observed start day. A matching accepted patient, encounter and day establishes index evidence. Other qualifying observed encounters provide independent clinical evidence. The alternative `index_only_v1` uses only verified qualifying index days. Ordinary ambulatory, flow, lab-result recording, vital-recording and observability dates can flag candidate contradictions. Unknown date roles, result posting, administrative activity, orders and length of stay cannot establish survival. Clinical tables are concept-filtered, and the four-field flow table lacks derivation flags. Inspect policy and source coverage before clinical activation.

For each patient, retain the raw interval [L,U] and the latest credible day A across both variants. The constrained lower bound B is the later of L and A. Survival on a calendar day permits death later that day. A credible day after U flags the shared contradiction in every affected encounter. When the index day E lacks corroboration, an interval starting on or after E can still be evaluated. A feasible interval crossing or entirely preceding an unverified E yields an unresolved encounter. A linked patient with a known, dated anchor, documented source availability, complete horizon coverage and no recorded death still receives a captured-death proxy of zero. That result requires no assumption about the timing of a recorded death or about survival through the horizon.

## Field codebook

All outcome and evidence names below begin with `mortality_v2_`. The original linkage fields are `variant`, `index_event_id` (the parent's `pat_enc_hash`), `patient_id`, and `encounter_id`. They retain their string types. Dates are nullable calendar dates. Parquet preserves nullable integers, floating-point probabilities and Booleans.

| Field suffix | Meaning |
| --- | --- |
| `death_month_raw`, `death_month_convention` | Single distinct non-NULL raw token when present, and the versioned following-month convention. |
| `death_record_state`, `patient_linked`, `death_month_available` | Valid, no record, malformed, conflicting distinct valid months, mixed valid/malformed, or unavailable patient source. A known sentinel requires an available death field. Absent linkage and a linked record with unavailable death-month capture are distinguishable. |
| `death_source`, `death_records_json` | Death-specific origin where available, and protected original token/record references. Canonical schema 1.0 lacks a death-specific origin field. The audit can stratify by a death-origin token from a separately authenticated raw patient file. |
| `death_record_count`, `distinct_source_records`, `distinct_valid_months`, `malformed_record_count`, `empty_record_count` | Counts that preserve duplicates and distinguish malformed and sentinel records, including in patients with disagreeing months. |
| `death_date_lower_raw`, `death_date_upper_raw`, `patient_death_date_lower` | Raw interval and shared patient-level lower bound under the selected policy. A lower bound above the upper bound documents a contradiction. |
| `last_confirmed_alive_date`, `last_independent_alive_date`, `last_verified_index_date` | Latest credited day and its independent clinical and verified-index components. |
| `alive_evidence_count`, `last_independent_alive_domain`, `alive_evidence_policy` | Number and latest domain of credited independent observations, and policy identifier. |
| `last_recorded_activity_date`, `latest_candidate_date`, `candidate_contradiction`, `verified_contradiction` | Recorded activity and candidate evidence are retained separately from proven chronology conflicts. |
| `index_date`, `anchor`, `index_verified` | Accepted qualifying-event date, anchor role and verification of a same-encounter alive observation on that day. |
| `death_date_lower`, `death_date_upper`, `chronology_conflict`, `conflict_reason` | Encounter timing bounds and evidence of a clinical, qualifying-index, or combined contradiction. The encounter lower bound can be unavailable with a known patient interval. |
| `admin_cutoff`, `{h}d_coverage` | Authenticated administrative coverage through a specific day and complete/incomplete/unknown horizon status. Extraction dates and observed maxima cannot establish coverage. |
| `{h}d_state`, `{h}d_lower`, `{h}d_upper`, `{h}d_prob_uniform`, `{h}d_midpoint` | Certainty and four estimates for captured death in the inclusive window. The 60-day fields are primary candidates. The same contract supports 30, 90 and 365 days. |
| `{h}d_survival_confirmed`, `{h}d_survival_basis` | Independent determination of evidence through the window. A credible observation or valid death lower bound strictly after H confirms survival. An observation on H alone does not. Evidence remains accessible on unresolved rows. |

For H = E + h calendar days, the evaluable rows have these numeric values.

| State | Lower / upper | Uniform / midpoint |
| --- | --- | --- |
| `definite_in_window` (U ≤ H) | 1 / 1 | 1 / 1 |
| `possible_in_window` (B ≤ H < U) | 0 / 1 | (H − B + 1) / (U − B + 1), and 1 if the earlier middle day falls on or before H |
| `recorded_death_after_window` (B > H) | 0 / 0 | 0 / 0 |
| `no_record_survival_confirmed` or `no_record_survival_unconfirmed` | 0 / 0 | 0 / 0 for the captured-death proxy |

Missing index, unresolved anchor evidence, malformed/mixed/conflicting/unavailable source, and verified chronology conflicts yield NULL modeled estimates. Conflict and source states remain visible when coverage is also missing. A known cutoff before H permits a definite positive only if the entire feasible event interval lies within documented coverage and the outcome window. All other incomplete or unknown fixed-window estimates are NULL. In R, Python or Stata, retain these missing values when reading, comparing, renaming or exporting fields. In Stata, use an explicit unique short-name mapping for long field names.

## Run and verify

Create a private YAML configuration outside Git. Use absolute, non-symlinked paths. Supply `database`, `source_database_sha256`, `source_manifest_sha256`, `catalog_sha256`, `parent_bundle`, `parent_receipt`, `parent_receipt_sha256`, and `parent_validation_report` from the trusted release record. For the source audit, supply the original `raw_input_root` and authenticated `compatibility_database` when available. `partitions` controls patient-hash partitioning of source aggregation, private reporting and product files (default 8). Set it to 128 for large private workloads at the default 2048 MiB DuckDB memory limit. The connection uses one thread and external spill. Set `evidence_policy` explicitly when reproducing an alternate policy. The authenticated coverage statement must apply to the index population and relevant dates. If its lower time boundary or scope makes coverage ambiguous, leave the cutoff unknown. To use a documented cutoff, provide `coverage_receipt` and its trusted `coverage_receipt_sha256`. The receipt is a JSON object containing `source_manifest_sha256`, an ISO `admin_cutoff`, and recorded `provenance`. Optional six-digit `min_reported_month` and `max_reported_month` record source-supported token limits.

Set `CFG` to that configuration and `RUN` to a fresh external private directory. The work directories must be disjoint from inputs and products. The audit scans the accepted patient scope, verifies optional source lineage and writes an aggregate investigator report with its inventory. The build and validation commands issue separate candidate artifacts and engineering evidence.

```sh
uv run --locked trinetx-preprocessing audit-mortality-source \
  --config "$CFG" --output-dir "$RUN/audit" --work-dir "$RUN/audit-work"
uv run --locked trinetx-preprocessing build-mortality-v2 \
  --config "$CFG" --output-dir "$RUN/bundle" --work-dir "$RUN/build-work"
uv run --locked trinetx-preprocessing validate-mortality-v2 \
  --config "$CFG" --bundle "$RUN/bundle" \
  --output-dir "$RUN/validation" --work-dir "$RUN/validation-work"
```

The reader requires the independently trusted SHA-256 of the validation receipt. It checks the contract, parent bindings, report and each partition before exposing data. Select a variant explicitly. To attach columns to a complete parent frame, call `join_mortality_v2` with that parent’s trusted manifest digest and variant. Read patient-level evidence with `iter_patient_batches()`. The Parquet row order has no clinical meaning.

```python
from trinetx_preprocessing.encounters.mortality import open_mortality_v2

with open_mortality_v2(
    bundle, variant="FULL_DATA", receipt_path=validation / "receipt.json",
    expected_receipt_sha256=trusted_digest,
    validation_report_path=validation / "validation.json",
) as mortality:
    for batch in mortality.iter_batches():
        consume(batch)
```

## Interpretation and study handoff

The [encoding audit](MORTALITY_ENCODING_AUDIT.md) tests whether the documented
rounding convention is compatible with observed survival in a given extract.
The example wording below describes the original companion specification.

**Suggested methods wording.** We evaluated recorded death from the qualifying clinical event through day 60, inclusive. We interpreted the reported value under the documented following-month convention. We reconstructed the preceding month and narrowed its feasible dates using credited evidence of survival, allowing death on the same day. We report the definite and possible proportions and the mean probability under a uniform distribution over feasible calendar days. These bounds quantify timing uncertainty among captured deaths. Incomplete ascertainment can also affect mortality estimates.

The private reconciliation displays the historical first-day rule and captured-day timing side by side even when fixed-window risk is unavailable. The clinical date coverage table counts distinct patients with a staged date for each candidate or verified role, within each variant. Its ranges summarize the staged dates, which include patient/domain maxima. Review evaluable counts, unique patients, repeated encounters, source capture and candidate/verified chronology conflicts. Use fixed denominators within each sensitivity scenario. The conflict-uncertain scenario includes otherwise covered contradictions at the two extremes. Between-group differences use opposite group assignments as well as both groups at the same extreme. A timing bound is distinct from a sampling confidence interval. No acceptable conflict-rate threshold has been established.

For downstream multiple imputation, sample one feasible day per patient per draw across all encounters, retain within-patient correlation, and specify clustering and uncertainty in the study analysis. Review inconsistent patient intervals before drawing. Uniform timing is an assumption, particularly after acute illness. A survival model needs an interval-censored estimand and defensible censoring. ABG/VBG study adoption requires a separate approval, pinned input, and rerun of affected analyses and caches.
