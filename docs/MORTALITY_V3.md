# Joinable mortality v3

Use `open_mortality_v3` and `join_mortality_v3` to attach captured-death
timing through days 60 and 90 to accepted encounters. Mortality v3 contract
1.0 has one row per original encounter in each variant. The earlier
[mortality v2](MORTALITY_V2_CONTRACT.md) implements a preceding-month
definition and a separate follow-up coverage policy. The [encoding
audit](MORTALITY_ENCODING_AUDIT.md) provides the aggregate reference for v3.

## Load the variables

Install the pinned wheel or merged revision in the private release handoff.
Use its trusted receipt hash, validation report, parent manifest hash and
bundle locations. In this example, `parent` is the complete accepted frame for
the selected variant, loaded with the encounter reader. A projection with
just the original linkage columns and the covariates of interest is sufficient.
Join before subsetting for a study.

```python
from trinetx_preprocessing.encounters.mortality import join_mortality_v3, open_mortality_v3

columns = [
    "mortality_v3_is_first_index",
    "mortality_v3_60d_state", "mortality_v3_60d_lower", "mortality_v3_60d_upper",
    "mortality_v3_90d_state", "mortality_v3_90d_lower", "mortality_v3_90d_upper",
]
variant = "AFTER_EXCLUSION"
with open_mortality_v3(
    bundle, variant=variant, receipt_path=receipt,
    expected_receipt_sha256=trusted_receipt_sha256,
    validation_report_path=validation_report,
) as outcome:
    joined = join_mortality_v3(
        parent, outcome, parent_variant=variant,
        parent_manifest_sha256=trusted_parent_manifest_sha256, columns=columns,
    )

earliest = joined.loc[joined["mortality_v3_is_first_index"]]
print(earliest["mortality_v3_60d_state"].value_counts(dropna=False))
print(earliest[["mortality_v3_60d_lower", "mortality_v3_60d_upper"]].mean())
```

Use the full joined frame for an encounter denominator. For each variant the
earliest-index flag selects one row per patient by index date (missing last),
then original encounter and event keys. A patient can occur in both variants.
To stream Arrow batches, run this loop inside the `with open_mortality_v3(...)`
block. The projection includes all four required linkage keys.

```python
batch_columns = ["variant", "patient_id", "encounter_id", "index_event_id", *columns]
for batch in outcome.iter_batches(columns=batch_columns):
    print(batch.num_rows)
```

The private handoff includes a runnable complete-parent example and expected
aggregate counts.

## Outcome codebook

Each window includes the accepted index day and the horizon day. For a reported
month of April, the two candidate death intervals are March 1–31 and April
1–30. A qualifying measured blood gas on April 15 rules out the March interval
and leaves April 15–30 feasible. Death later on the measurement day is allowed.
The evidence criteria, including gas codes, source precision and observed
acute-care starts, follow the [encoding audit](MORTALITY_ENCODING_AUDIT.md).

In field names below, `H` is `60` or `90`. Both endpoints describe **captured
death**. The lower and upper indicators allow the caller to summarize all
charts on the same denominator.

| `mortality_v3_Hd_state` | `_lower` | `_upper` | Interpretation |
| --- | ---: | ---: | --- |
| `definite` | 1 | 1 | Every feasible date, across the surviving conventions, falls inside the window. |
| `possible` | 0 | 1 | Some feasible dates are inside and some outside. The conventions can disagree. |
| `outside` | 0 | 0 | All feasible dates lie outside the window. |
| `no_record` | 0 | 0 | A dated index and available death field with a blank or zero sentinel. Capture of additional deaths remains unknown. |
| `unresolved` | 0 | 1 | Missing index, invalid or unavailable death source, or credible survival beyond both candidate intervals. The two values are sensitivity extremes. |

A late March interval that straddles day 60 is possible. A gas in May for an
April death-month token contradicts both March and April and is unresolved.
Both charts contribute to the denominator; the state records why their
bounds span zero and one. A missing index takes precedence over a blank death
record.

All non-key fields have prefix `mortality_v3_`.

| Field suffixes | Meaning |
| --- | --- |
| `Hd_prior_state`, `Hd_reported_state` | Classification for each month separately. `before` and `after` distinguish death before index and after the horizon. `contradiction`, `missing_index` and `invalid_source` preserve the reason for uncertainty. Other labels are `definite`, `possible` and `no_record`. |
| `Hd_{prior,reported}_captured_lower`, `_captured_upper` | Fixed-denominator indicators under each candidate convention. |
| `Hd_{prior,reported}_prob_uniform`, `_prob_uniform_units` | Conditional sensitivity model assuming equally likely feasible days within that single month. Unresolved cases have a null probability. The integer units use the manifest's `probability_units_per_one` so sums can be reproduced. No weights are assigned to the choice between conventions. |
| `index_date`, `setting`, `is_first_index` | Original qualifying day, accepted setting and variant-specific patient selector. The linkage keys are `variant`, `patient_id`, `encounter_id`, and `index_event_id` (the parent's `pat_enc_hash`). |
| `record_state`, `death_origin`, `reported_month`, `birth_year` | Death-token validity and availability, authenticated raw death origin when present, first day of the encoded month as a month identifier, and available year of birth. `reported_month` has month precision. |
| `index_verified`, `index_evidence`, `index_gas_modality` | Respectively qualifying acute-start verification, evidence for survival at index, and original-key gas modality on that day. An uncorroborated administrative index retains its date. |
| `latest_gas`, `latest_acute`, `alive_through` | Latest qualifying patient-level gas, latest verified acute-care day, and latest credited survival day. Later care can constrain earlier repeated encounters. |
| `prior_start`, `prior_lower`, `prior_end`, `reported_lower`, `reported_end` | Raw preceding-month start, survival-constrained starts and candidate ends. A constrained start beyond its candidate end identifies an impossible interval. |
| `gas_days_in_reported_month`, `gas_days_after_reported_month`, `linked_gas_encounters_after_month`, `unlinked_gas_days_after_month`, `acute_encounters_after_month` | Patient-level counts underlying the chronology diagnostics. Distinct days and distinct encounters are counted separately. |

## Build and verify a release

Use the authenticated configuration from the reference audit, including the
same source, catalog, accepted parent and raw-origin provenance. Set `AUDIT`
to the previous private encoding audit directory and obtain `AUDIT_SHA`
from its trusted readback. The build, validation and work directories must
be fresh, disjoint from immutable inputs and located on private storage
outside the repository.

```sh
trinetx-preprocessing build-mortality-v3 --config "$CFG" \
  --output-dir "$RUN/bundle" --work-dir "$RUN/build-work"
trinetx-preprocessing validate-mortality-v3 --config "$CFG" \
  --bundle "$RUN/bundle" --audit-dir "$AUDIT" --audit-manifest-sha256 "$AUDIT_SHA" \
  --output-dir "$RUN/validation" --work-dir "$RUN/validation-work"
```

Validation revision `2` rebuilds the evidence from the authenticated source.
For every saved encounter, it checks the patient's death record and longitudinal
gas and acute-care history, then checks the gas and acute-care evidence at the
original encounter and index day. It also verifies the accepted keys, anchor
dates, first-index flags, both horizon classifications and the audit tables at
both grains. The report and receipt both carry `validation_revision: "2"`.
Earlier receipts can still be opened with their original trusted hash. They
identify the earlier parent-key, row-consistency and aggregate checks.

The reader requires the validation receipt and its independently trusted hash.
Empirical counts and release locations belong in the private handoff.
