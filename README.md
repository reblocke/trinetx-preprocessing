<a id="trinetx-preprocessing-pipeline"></a>
# TriNetX preprocessing: source and encounter data creation

<a id="overview"></a>
This public repository normalizes captured TriNetX exports into a canonical,
manifest-bound source DuckDB and creates reusable encounter-level feature
bundles. Study cohort decisions, GLP-1 indications, weights, prevalence,
figures and reporting belong to the study repositories. The patient-level GLP-1
study is owned by
[glp1-eligibility-hypercapnia](https://github.com/reblocke/glp1-eligibility-hypercapnia);
[trinetx-hypercapnia-code](https://github.com/reblocke/trinetx-hypercapnia-code)
retains the monolith references and separately managed compatibility adoption.
The direct Stata implementation, accepted Python port and 36-file CSV/DTA
workflows remain reproduction references. No real TriNetX records or private
validation artifacts belong in this repository.

[Current delivery status](docs/CURRENT_STATE.md#current-delivery-status) is the
authoritative product, acceptance, consumer and pin summary;
[encounter preprocessing](docs/ENCOUNTER_PREPROCESSING.md) is the maintained
production and verification runbook. The approved patient-level GLP-1 method
uses the first arterial-testing **date** on D or D+1. The historical elapsed
first-24-hour rule cannot be recovered from date-only records and is superseded;
no new timestamp acquisition is required by this work. See the
[precision evidence and calendar-date decision](docs/GLP1_TIMESTAMP_SOURCE_GAP.md).
Engineering source/encounter acceptance, interface qualification, default-branch
delivery and clinical study readiness remain separate.
The [Air/Mini handoff checkpoint](docs/CROSS_MACHINE_HANDOFF.md) records current
source mirrors, retained consumer pins, installed-interface checks and delivery
gates.

## Products and handoff

| Product | Role and source authority | Unit/key and consumer | Validation boundary |
| --- | --- | --- | --- |
| `trinetx_preprocessed.duckdb` | Canonical captured-source product from normalized exports; supplies clinical evidence and catalog provenance | Source patient, encounter and event records; upstream builders and downstream source readers | Manifest/schema/catalog validation; source acceptance is separate from encounter acceptance |
| Authenticated compatibility companion DuckDB | One-time authorized import of the original accepted 36-file snapshot; preserves legacy population and transformation inputs | Original compatibility rows/partitions; encounter builder | Input identity and cell comparison; bypasses an unexplained canonical-projection membership mismatch without repairing it |
| FULL_DATA and AFTER_EXCLUSION encounter bundles | Independently transformed legacy bases enriched from canonical clinical evidence | One row per original string `patient_id` + `encounter_id` within each variant; downstream encounter reader | Retained-reference comparison, coverage and full artifact validator, followed by separately recorded acceptance |
| Per-variant evidence, dictionary, quality summary and manifest | Catalog-element records, availability and output interpretation | Encounter/evidence keys; consumers and reviewers | Inventory/hash/schema gates do not establish clinical eligibility or complete capture |
| [Joinable mortality v3](docs/MORTALITY_V3.md) | Captured death at 60 and 90 days allowing the preceding or reported month, narrowed by measured blood gas and verified acute-care dates | One keyed row per accepted encounter, with an earliest-index flag for each patient in each variant | Validated private bundle, Python join and sensitivity bounds |
| [Mortality v2](docs/MORTALITY_V2_CONTRACT.md) | Preceding-month interpretation with its own coverage and survival-evidence policies | Patient evidence plus one summary per accepted encounter | Earlier opt-in definition with a version-specific reader |
| [Mortality encoding audit](docs/MORTALITY_ENCODING_AUDIT.md) | Comparison of the two month interpretations and their agreement with measured care | Aggregate CSV tables and an investigator report | Reference for validating v3 timing summaries |
| Historical CSV/DTA bridge | 36 CSV compatibility exports and frozen Stata/Python references | Legacy table/analysis contracts; reference reproduction | Historical parity and corrected-source gates are scoped to their named heads |

See [schema, independent-variant and timing details](docs/ENCOUNTER_PREPROCESSING.md#products-and-grain),
[source contract](docs/DATA_CONTRACT.md) and
[validation boundaries](docs/VALIDATION.md).

## Choose a route

| Task | Access, input and working directory | Output and success check |
| --- | --- | --- |
| Small public example | From this repository root, use bundled fixtures and a new external output root with the command below | Synthetic source DuckDB plus 36 CSVs; inspect output and successful exit. This does **not** exercise `build-encounters`. |
| Restricted source/encounter production | Approved raw exports and authenticated companion under private external roots; follow the [encounter runbook](docs/ENCOUNTER_PREPROCESSING.md#run) from this checkout | Independent bundles and evidence; stage completion is not validation or acceptance. Do not repeat the one-time import without its identity authority. |
| Bundle validation | Approved existing private bundle; run the [artifact validator](docs/ENCOUNTER_PREPROCESSING.md#run) in a new private work directory | Validation report plus separate retained-reference comparison and acceptance review. A downstream reader hash check is narrower. |
| Downstream consumption | Validated bundle and approved study context; use the upstream [trusted consumer interfaces](#trusted-consumer-interfaces) | Read-only encounter rows; study selection belongs to the child study repository. |
| Historical reproduction | Preserved reference inputs and approved environment; use the [operator and legacy notes](docs/OPERATOR_AND_LEGACY_GUIDE.md) | Historical CSV/DTA or comparison artifacts, evaluated against their own dated receipts. |

<a id="quickstart-synthetic-fixtures"></a>
## Small public source example

Review `scripts/run_synthetic_example.py` and the fixture before running. With
Python/`uv` available, from this repository root, choose a fresh external
output directory for each run. The helper invokes the source builder with
`--replace`, so do not reuse a directory containing earlier evidence:

```bash
uv sync --locked
EXAMPLE_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/trinetx-readme.XXXXXX")"
uv run python scripts/run_synthetic_example.py \
  --output-root "$EXAMPLE_ROOT"
```

The helper writes `config.yaml`, `work/` and `output/` under that new root and
calls `build-preprocessed` on the bundled fixtures.
Check its exit status and `output/trinetx_preprocessed.duckdb` plus the 36
compatibility CSVs there. This is a source-builder smoke, not an
encounter-interface fixture, private full-data build or scientific validation.

## Scientific and access limits

Both encounter variants preserve repeated encounters; `first_encounter` is a
flag, not a row filter. AFTER_EXCLUSION is independently derived, with its own
timing and imputation, and cannot be recreated by filtering FULL_DATA. Join by
original string patient and encounter keys, never variant-specific encoded IDs.
The daily anchor supports inclusive calendar-day windows; source timestamps and
raw versus normalized units remain distinct. Observed history is not proof of
continuous capture, a missing record is not a negative, and catalog source
candidacy is not cohort eligibility. The canonical compatibility projection
mismatch remains unexplained. See the [encounter contract](docs/ENCOUNTER_PREPROCESSING.md#time-evidence-and-missingness)
and downstream [known scientific limits](https://github.com/reblocke/trinetx-hypercapnia-code/blob/master/docs/ENCOUNTER_PREPROCESSING.md#known-scientific-limitations-retained).

Real exports, manifests, spill, row-level outputs and validation reports stay
outside this public Git checkout under approved private storage. No restricted
import, full build or data acceptance is implied by these instructions.

## Source-builder and historical operator detail

The former root README's source commands, profiling, milestone evidence and
legacy comparison instructions are preserved in the
[operator and legacy guide](docs/OPERATOR_AND_LEGACY_GUIDE.md). For current
encounter build order use the [runbook](docs/ENCOUNTER_PREPROCESSING.md#run).

<!-- Preserve historical README section anchors for inbound links. -->
## Unified preprocessing product

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#unified-preprocessing-product).

## Cohort-source handoff

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#cohort-source-handoff).

## Downstream GLP-1 analysis

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#downstream-glp-1-analysis).

## Real data placement (do not commit)

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#real-data-placement-do-not-commit).

## CLI basics

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#cli-basics).

## Performance

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#performance).

## Golden-master validation

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#golden-master-validation).

## Tests + quality checks

See the [preserved operator detail](docs/OPERATOR_AND_LEGACY_GUIDE.md#tests--quality-checks).

## More docs
- `docs/CURRENT_STATE.md`: delivered capabilities, pending gates, and restart boundary
- `docs/ONBOARDING.md`: step-by-step setup + legacy notebook notes
- `docs/CONFIG.md`: config file details
- `docs/DATA_CONTRACT.md`: inputs, outputs, and required columns
- `docs/ARCHITECTURE.md`: pipeline structure

## Return outcomes

The opt-in `build-returns` and `validate-returns` commands produce and validate
a separate outcome bundle. Select `--contract-version 2.0` for the approved
calendar-day definition; the command default remains v1. See the
[return contract](docs/RETURN_CONTRACT.md) and
[acceptance status](docs/RETURN_ACCEPTANCE.md). The earlier sealed revision
has private acceptance; integration with current `main` requires its own gates.

## Trusted consumer interfaces

Use `trinetx_preprocessing.encounters.reader` for accepted encounter features,
companions and lazy DuckDB scans. Use
`trinetx_preprocessing.encounters.return_reader` for verified return summaries
and complete original-parent joins. Both require caller-supplied receipt trust;
production never falls back to the separate development encounter reader.

The generic aggregate report is available through:

```bash
python -m trinetx_preprocessing.encounters.return_quality \
  --bundle <accepted-return-bundle> --receipt <acceptance-json> \
  --trusted-acceptance-sha256 <trusted-digest> \
  --validation-report <validation-json> --output <fresh-external-directory>
```

See [shared reader migration](docs/SHARED_READER_MIGRATION.md) and
[testing](docs/TESTING.md) for qualification scope. Study index selection,
eligibility, weights and clinical reporting belong to the child repositories.

The separate `encounters.calendar_covariates` interface maps caller-supplied
encounter keys to available current/prior/calculated BMI and inherited
demographic fields. It preserves missingness and records measurement dates;
it does not choose study indexes or rebuild accepted encounter bundles.
See the [mapping contract](docs/CALENDAR_COVARIATES.md) and the
[downstream change audit](docs/DOWNSTREAM_PREPROCESSING_AUDIT.md).

## Maintenance and contact

Contact the repository maintainer by opening a
[GitHub issue](https://github.com/reblocke/trinetx-preprocessing/issues) for
setup questions, reproducibility problems, or proposed changes.

## Citation and license
Cite the GitHub repository URL and the commit or release used. No publication DOI
is assigned to this repository. Code is MIT licensed; see `LICENSE`.
