# Testing

## Goals
- Make correctness cheap to verify.
- Guard against silent behavior change during refactor.
- Keep tests free of confidential data.

## E2E first

Follow the owner-required [testing policy](../AGENTS.md#testing-policy).
Highly prefer E2E as the sole testing mechanism. Never write unit tests after
implementation. If isolation is necessary, first write down the ways the system
could fail and the failures missing from E2E coverage, then write the code.

The primary synthetic workflows exercise the complete CSV and chunked Parquet
pipeline, `run`/`baseline`/`compare`/`profile`, a repeatable canonical-source
build, and the 36-file compatibility contract. Expected schemas come from the
frozen fixture, independently of the implementation constant.

The [2026-09-25 review](testing_review.md) accounts for every original test
function, records deleted duplication, and justifies retained checks. These
exceptions include:

1. Clinical boundaries, missingness, duplicates, ties and malformed values absent
   from the three-encounter E2E fixture, exercised through stage integrations or
   necessary isolated regressions.
2. Cohort-source contract tests: manifest/schema/catalog validation, required
   element and catalog-pin failures, read-only external spill cleanup, and
   traditional-rule coverage
3. GLP-1 migration tests: direct-raw versus adapter-backed source and downstream
   parity across all five clinical domains, including traditional-only source
   candidates and concept-independent raw observability
4. Return-outcome tests: opt-in synthetic episode, ICD/gas, partition/resume,
   artifact-identity and summary reconciliation checks. The private source
   capability preflight must pass before any outcomes-only resource pilot or
   build; public fixtures never replace that gate.

A component test with a mocked parent/source validator is not complete
source-to-parent-to-returns E2E coverage. Private acceptance requires the real
parent/source gate and a locked full build. The original sealed revision passed
those gates; the integrated revision needs its own acceptance. See
[RETURN_ACCEPTANCE.md](RETURN_ACCEPTANCE.md).

For the calendar-day v2 return partition, use a new external directory:

```bash
uv run python scripts/verify_return_v2_partition_e2e.py /external/new-return-e2e
uv run python scripts/verify_return_v2_partition_e2e.py \
  /external/new-return-e2e --verify
```

This E2E retains synthetic source data, all six outputs at one and three
partitions, hand-authored results, independent reconciliation, adversarial
corruption results, code/fixture/script identities and SHA-256 inventory. Its
receipt identifies its partition scope; it does not replace full manifest-bound
parent/source validation or private C4 acceptance.

## Retained E2E artifact

### Joinable mortality v3

The [v3 oracle](../tests/fixtures/mortality_v3/) records hand-calculated keyed
expectations for inclusive 60- and 90-day outcomes. The installed E2E builds,
validates and opens a bundle, exercises the complete-parent join and checks
that source, audit and product mismatches fail validation.

```sh
python scripts/verify_mortality_v3_e2e.py "$EVIDENCE" --require-installed
python scripts/verify_e2e.py --verify "$EVIDENCE" --manifest-sha256 "$DIGEST"
```

`DIGEST` is the separately retained SHA-256 of `mortality_v3_e2e.json`.
Private release verification additionally reconciles the saved product with
both accepted parent variants and the frozen encoding audit.

### Mortality encoding audit

Use the [hand-calculated cases](../tests/fixtures/mortality_encoding/) to verify
calendar boundaries, patient and encounter denominators, numeric gas linkage,
death-record provenance and paired 60- and 90-day timing. In the installed
wheel environment, use a fresh external output directory for the evidence.

```sh
python scripts/verify_mortality_encoding_e2e.py "$EVIDENCE" --require-installed
python scripts/verify_e2e.py --verify "$EVIDENCE" --manifest-sha256 "$DIGEST"
```

`DIGEST` is the trusted SHA-256 of `mortality_encoding_e2e.json`.

### Mortality v2 companion

The hand-authored [calendar and coverage fixtures](../tests/fixtures/mortality_v2/)
precede the implementation. The mortality runner exercises both accepted variants,
the private-audit interface on synthetic data, the validator, and the pinned
reader. Run in a fresh directory, then use the independently retained receipt
digest for readback.

```bash
uv run --locked python scripts/verify_mortality_v2_e2e.py /external/new-mortality-e2e
uv run --locked python scripts/verify_e2e.py --verify /external/new-mortality-e2e \
  --manifest-sha256 <trusted-synthetic-receipt-digest>
```

For an installed run, invoke the same scripts with a noneditable wheel’s
interpreter, remove `PYTHONPATH`, and pass `--require-installed` to the first
command. The legacy E2E and installed encounter and return readers remain
independent regression checks. Private receipts and empirical findings are
reviewed separately under the [mortality contract](MORTALITY_V2_CONTRACT.md).

The separate bounded-resource E2E runs the builder and audit with one partition
and with multiple lower-memory partitions. Its repeated synthetic patients
have independent expected numerators, denominators and distinct-patient counts
for both variants. The verifier compares complete aggregate reports and outcomes.

```bash
uv run --locked python scripts/verify_mortality_resource_e2e.py /external/new-resource-e2e
uv run --locked python scripts/verify_e2e.py --verify /external/new-resource-e2e
```

### Calendar covariate mapping

The separate mapping E2E retains the 11-key source-to-Parquet/reader oracle and
27 adversarial/control scenarios, including invalid dates/keys, input shadowing,
rounding, unknown evidence, destination reuse and product/manifest corruptions.
It records command, fixture/runner/package identities, versions, JUnit results,
source stability and a complete artifact inventory. Use a new external directory:

```bash
uv run --locked python scripts/verify_calendar_covariates_e2e.py /external/new-covariates
uv run --locked python scripts/verify_calendar_covariates_e2e.py \
  /external/new-covariates --verify --receipt-sha256 <printed-receipt-digest>
```

For noneditable qualification, copy that runner and
`tests/test_calendar_covariates_e2e.py` to matching `scripts/` and `tests/`
directories outside the checkout. Run the installed wheel's Python with
`PYTHONPATH` removed and `--require-installed`, then read back with `--verify`.
Hosted CI performs and retains both routes. The existing
`scripts/verify_e2e.py` pipeline workflow remains the historical-product
regression check. Synthetic mapping evidence does not qualify private source
coverage, a downstream cohort or clinical results; see the
[audit boundary](DOWNSTREAM_PREPROCESSING_AUDIT.md).

### Return execution redesign

The opt-in redesign has three retained workflows. Each requires a new external
directory and records its runner, inputs, environment, result and artifact hashes:

```bash
uv run python scripts/verify_return_execution_e2e.py /external/return-execution
uv run python scripts/verify_return_product_e2e.py /external/return-product
uv run python scripts/verify_return_lock_e2e.py /external/return-lock
uv run python scripts/verify_return_worker_lifetime_e2e.py /external/return-worker-lifetime
uv run python scripts/verify_e2e.py --verify /external/return-product \
  --manifest-sha256 <sha256-of-e2e.json>
```

The execution workflow covers raw-history staging, all 32 source buckets with
typed empty files and metadata counts, multiple-piece consolidation, durable
completion events, exact clinical parity and corruptions. It requires a
completion event for every independently compared canonical bucket and
it rejects an unchanged row moved into a wrong bucket even after local hashes
are rebound, along with lost duplicates and type drift. Duplicate NULLs and
special floating values retain the original independent multiset oracle;
same-count NaN corruption is rejected by both comparators. The product workflow
validates a real synthetic canonical source
and parent, runs direct/staged production and independent validation, exercises
interruption/reuse and the locked controller, compares all tables, and seals a
synthetic product. Its labeled pilot/runtime fixtures make no performance claim.
The lock workflow checks ownership after controller death with an active worker.
The worker lifetime workflow retains native process observations across complete
synthetic build/validation job sequences at one, two and four workers. Deliberately
retained touched pages detect process reuse independently of scheduler state.
It also checks uneven/empty lists, failure and abrupt-exit propagation, iterator
closure, and controller-death lock ownership at every supported worker count.
Partition jobs run in importable spawned workers even at one worker; each result
is exposed only after its single-job executor has joined. Production and
validation events additionally retain worker start, job exit and reap records.

For installed-pair verification, build noneditable upstream and downstream wheels
and install into an isolated environment using downstream's pinned Python and
locked dependencies. Copy the drivers and their synthetic fixtures outside both
checkouts, remove `PYTHONPATH`, and run the execution/product drivers with
`--require-installed`. Add `--consumer` to the product driver to exercise the
upstream trusted reader, exact joins and report. Also run upstream's
`scripts/verify_return_reader_e2e.py --require-installed` and
`scripts/verify_encounter_reader_e2e.py --require-installed`. These standalone
reader drivers require only the noneditable upstream wheel. The GLP-1 child's
`scripts/verify_installed_interfaces_e2e.py` consumes the retained encounter
fixture and exercises its installed audit, rounding and packaged policy.
Retain wheel hashes and read back every E2E manifest. These checks do not
replace the single final private acceptance and committed-pin release checks.

The retained calendar transport runner also supports `--require-installed`.
Copy it and `tests/test_cohort_source_calendar_history.py` to matching
`scripts/` and `tests/` directories outside the checkout, then run it with the
noneditable wheel's Python and `PYTHONPATH` removed. Its receipt hashes the
actual imported package modules before and after execution. Retain the wheel
alongside the fixture, runner and receipt, and use its existing `--verify`
mode with the trusted receipt digest for independent readback.

The encounter closeout E2E additionally drives all six retained runner CLIs
against existing passed/failed/file/symlink destinations and concurrent fresh
claims. A payload-stage fixture forces contention and a post-claim error;
commands, copied CLI sources, output histories and results are retained.
Actual SQL/Parquet workflows remain separate required checks. See
[audit failure scenarios](AUDIT_CORRECTIONS.md).

Use a **new external directory**. The runner rejects existing directories and
symlinked ancestors; on macOS use `/private/tmp` rather than the `/tmp` symlink.

```bash
uv run python scripts/verify_e2e.py --output-dir /external/new-e2e-run
uv run python scripts/verify_e2e.py --verify /external/new-e2e-run \
  --manifest-sha256 <printed-manifest-sha256>
```

The directory retains the exact command, JUnit, stdout/stderr, exit status,
source/configuration/fixture snapshot, lockfile, environment versions and all
five workflows' generated products. A JSON manifest inventories their bytes
and SHA-256 hashes. Verification checks the inventory and recorded outcome;
an empty/skipped/failed selection or missing saved outputs cannot pass. Failed
runs retain a failed receipt. Treat the printed manifest hash as an independent
integrity anchor, not a signed acceptance seal.

Repeat from the recorded revision with matching source hashes, or restore the
retained `source/` files into a separate checkout of that revision, run
`uv sync --locked`, and use a new output directory. The snapshot excludes private
data. Preserve the original evidence at its recorded location because pytest
creates absolute internal symlinks. Timings, temporary paths and logs may differ
between runs. The existing E2E assertions verify deterministic output contracts.
Some retained outputs deliberately contain negative-case corruption; the bundle
is synthetic test evidence, not an accepted canonical product. Review before
publishing generated artifacts.

## Commands
```bash
uv run ruff format --check .
uv run ruff check .
uv lock --check
uv run pytest -q
uv run python -m trinetx_preprocessing --help
uv run python -m trinetx_preprocessing validate-cohort-source --help
uv run python -m trinetx_preprocessing build-returns --help
uv run python -m trinetx_preprocessing validate-returns --help
```

The full suite includes the justified isolated and adversarial checks. Its pass
does not replace the retained E2E artifact or private scientific acceptance.

## Fixtures
- Put only synthetic or de-identified fixtures under `tests/fixtures/`.
- Prefer tiny tables that still exercise edge cases (missing values, duplicates, etc.).

## Regression strategy (recommended)
- Snapshot key outputs (or hashes) from the legacy pipeline on a fixture dataset.
- In CI/local runs, regenerate outputs from the refactored pipeline and compare.
- For real-data golden-master validation, hash approved local legacy outputs with
  `hash-outputs --scope final --hash-chunk-rows 100000`, hash refactor outputs
  the same way, and compare with `compare-manifests --report`. Summarize the
  gate with `validation-status` and save JSON/Markdown reports under the
  private external validation root. Do not commit row-level outputs or
  unreviewed manifests.
- `validation-status` remains the strict historical-parity gate. Milestone 2's
  corrected release evidence is the explicit exception documented in
  `docs/VALIDATION.md`; it does not claim a ready strict status while source
  encounter-setting conflicts remain unadjudicated.
- Current code/API and synthetic CI acceptance does not claim a private
  full-data run for the expanded traditional catalog or current GLP-1 adapter.
  See `CURRENT_STATE.md` and `VALIDATION.md` before making cutover claims.

## Selecting checks for an update

Use [UPDATE_VERIFICATION.md](UPDATE_VERIFICATION.md) for change-based routing,
exact source-mode comparison, safe staged-product reuse, and compact private
receipts. Public checks do not authorize source cutover.
