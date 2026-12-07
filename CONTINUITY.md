# Continuity

## Goal (incl. success criteria)
Current owner request: complete approved PR28 merge, Air reauthentication and
reviewed BMI mapper pin adoption. Preserve dirty/frozen references and qualified
clinical runtimes; update the active dependency profile separately from existing
private configurations/products. PR28 and child PR11 are merged and their
installed pair is qualified. Authentication status stays in the private handoff.

The following audit implementation is qualified and merged through PR28:
Audit downstream preprocessing adaptations and the unpublished BMI mapping,
fix reproduced upstream defects, qualify the additive interface and publish a
reviewable upstream PR with a human-readable inventory. Downstream changes,
private jobs, regenerated products and clinical decisions are excluded.
Preserve original/dirty worktrees and all historical receipts.

The following earlier return-repair goal is completed historical scope:
Implement and qualify narrow return audit revision 2 on a separate branch based
on qualified PR26 head `b744764`. Exclude derived/unknown dates from timing and
interval decisions, preserve valid-start all-cause events with unusable ends,
use calendar dates and prevent validation-report overwrite. Deliver a dependent
PR against `codex/shared-readers-closeout`, with final-head hosted CI and artifact
readback. No private job, regenerated product or downstream change is included.

The prior source transport/shared-reader audit corrections are qualified on
PR26 with a separately pinned draft GLP-1 child. Their delivery and readiness
scopes remain in docs/CURRENT_STATE.md; upstream merge and child activation are
separate owner decisions.

The earlier preprocessing closeout is completed historical scope: preserve and integrate the
remaining local fixes, finish the bounded GLP-1 source interface, and accept and
publish the calendar-day return product with an installed-reader handoff.
Preserve contract 2.0, both original variants, original keys and missingness.
The earlier combined upstream/downstream rollout remains historical scope;
downstream dependency pinning, publication and study analysis are handoff tasks.
All correctness gates and demonstrated runtime improvement remain mandatory.

## Constraints/Assumptions
Preserve FULL_DATA and AFTER_EXCLUSION membership, timing, repeated encounters,
and measurement imputation. No propensity models upstream. Private outputs remain
external. Execute on the Mac mini without changing drive state.

## Key decisions
2026-12-07 — The encounter parser accepts a newline between a complete date
and its time in a quoted CSV field. Both accepted variants passed installed
E2E readback for the multiline start and partial-month control. A private v3
rebuild was compared by original key with both pinned releases and the
preceding date-parser build. The receipts and comparison reports are private.

2026-12-07 — Restored verification for complete slash-separated and unpadded
encounter start dates. Both new source cases reproduced the prior failure
and passed the installed E2E in both variants. Compact timestamps and partial
months retained their expected behavior. A fresh private v3 build was compared
at every original key with both the original and the five-fix releases. The
two comparison reports and synthetic readback receipts are held privately.

2026-12-07 — The investigator requested fixes for the five PR31 review findings
and a private comparison of the corrected v3 classifications at every original
key. The installed revision 2 validator rejected an exchange of patient
evidence and classifications that had passed the original validator. The four
installed mortality E2Es and pinned artifact readbacks passed. The private
rebuild used the original release configuration. Both variants passed
source-key validation, complete-key comparison and receipt-pinned readback.
The aggregate transitions, denominators, source eligibility counts, corrected
wheel and release receipt are in the private comparison handoff.

2026-12-06 — The owner approved mortality v3 as a joinable, opt-in companion
using the frozen encoding audit rules. Delivery includes private keyed output,
per-variant readback, a pinned analyst example, and merge after checks. See
[the v3 contract](docs/MORTALITY_V3.md).

The installed v3 producer, validator and join passed the frozen keyed E2E.
The private builder issued the complete partition inventory. Direct readback
of the saved primary indicators reproduced the trusted audit bounds for both
horizons, both variants and both denominators. A release handoff uses the
independently pinned v3 validation receipt, merged installation and complete
parent joins. The receipt and analyst instructions are held outside Git.


2026-12-06 — The investigator authorized a separate diagnostic comparing
reported-month and preceding-month encodings against measured arterial and
venous PCO₂ dates. Each accepted variant retains its full population, with
patient and encounter comparisons for both horizons. See the
[diagnostic specification](docs/MORTALITY_ENCODING_AUDIT.md).

The installed encoding CLI passed the hand-authored calendar and horizon
oracles across partition counts. Independent readback of the private audit
reconciled the accepted populations, original index-month chronology, direct
PCO₂-code patient counts and paired window bounds in both variants. The
investigator interpretation and verifiable input/output identities are held in
the private handoff. Adoption of mortality labels is an investigator decision.


2026-12-06 — The investigator approved mortality v2 as a separate opt-in
companion using following-month rounding and the accepted qualifying-event day.
Retain proven positives under incomplete documented coverage and use timing
that is independently evaluable when index provenance is uncertain. A bounded
private input reconciliation is authorized. See [the contract](docs/MORTALITY_V2_CONTRACT.md).

The owner explicitly approved merge, reauthentication and the reviewed pin
update on 2026-10-17. PR28 merged at `751d794`; its complete tree equals qualified
`327c6ac`. The rebuilt wheel matches the hosted wheel and all 122 package modules
match merged source. The BMI child adopted that immutable revision and mapper
hash together through PR11 at `dd6b927`; only two configuration fields and docs
changed. Both machines passed the actual pin gate and all 28 mapper E2E cases.
The 16 preparation regressions passed after selecting the existing qualified R
library; the initial missing-jsonlite setup failure is retained. No clinical run,
private configuration migration or new product acceptance was performed.

On 2026-10-17 both primary upstream checkouts were synchronized to published
`787fba6`, preserving the Mini's local ledger edit in a named stash and both
old branches/recovery refs. Clean GLP-1/equity/model mirrors were fast-forwarded;
dirty BMI/bicarbonate and frozen monolith references were preserved. The Air's
GitHub token is invalid and SSH authentication failed. Verified Git bundles from
the authenticated Mini supplied current refs without transferring credentials.

The exact qualified mapper wheel passed the retained installed E2E on the Air;
the prior Mini qualification remains valid. The existing GLP-1 installed-interface
E2E passed against the new wheel on both machines. BMI's four shared-reader
module hashes remain identical; its historical mapper hash intentionally differs.
Do not replace the old runtime or change acceptance labels. See
docs/CROSS_MACHINE_HANDOFF.md for source roles, checks and remaining delivery.
The three published child launcher E2Es passed all 21 cases on each host.
Independent readback matched all installed upstream/GLP-1 payload files; only
host-local installation URL/cache metadata differs. Original dirty Mini and Air
file hashes remain unchanged. These are engineering checks, not clinical reruns.

The owner approved the downstream audit plan and focused fixes on 2026-10-17.
The separate audit branch starts at merged `787fba6` and adopts only the
reusable mapper from local `codex/broader-bmi-mapping` (`45d3fc0`, producer code
from `72c91a2`). Six downstream code/history snapshots and current remote heads
were inspected; all originals remain unchanged. The obesity-study original-list
correction supersedes its prior broader-population qualification for that use.

Pre-correction synthetic E2E retained ten failing cases: three case-only input
shadows, two blank provenance IDs, two malformed candidate-date cases and three
reader contract omissions. All 25 source-to-product E2E cases pass after focused
corrections, preserving the original numeric expectations and 18-column schema.
The retained runner passed all 28 cases in a distinct noneditable wheel,
and all five historical pipeline E2Es passed with artifact readback. The original
policy/codes and 18-column schema are unchanged; wheel bytes match all 122
package modules. Hosted CI/artifact readback gate publication qualification; no new private or
clinical acceptance is supplied. See docs/DOWNSTREAM_PREPROCESSING_AUDIT.md.

The owner reviewed and authorized PR26/27 merge on 2026-10-03. PR26 merged at
`e2c7251`, then PR27 at `787fba6`; the complete merged tree matched qualified
`dcfc677`. Hosted CI `37161443502` and retained artifact readback passed.
Source and accepted products were not regenerated.

The owner approved narrow return audit revision 2 on 2026-10-03. Concrete failure
scenarios were recorded before implementation in docs/RETURN_AUDIT_REPAIR.md.
Retained before-repair artifacts reproduce incorrect interval qualification,
clock-time conflicts and report overwrite. The corrected v2 partition E2E
passed 13 hand-authored audit cases and 16 semantic corruptions; existing
partial-start expectations remain unchanged. Execution and product E2Es passed,
including six native CLI report-publication cases. Independent readback verified
the artifacts and unchanged columns/types across all six public tables. Ruff
passes. Hosted final-head CI and its retained artifact readback are required for
delivery. Historical private acceptance is not reissued for these corrections.

The corrected transport and all six retained E2Es passed locally, including
concurrent directory ownership and preserved failure receipts. A distinct
noneditable wheel passed transport and real Parquet reader qualification outside
the checkout. Focused source tests passed; final-head hosted CI and child
installed-pair readback remain delivery gates.

The owner approved the bounded 2026-10-03 audit corrections: atomic retained E2E
directory ownership in six runners, source availability from the canonical input
inventory, collision-free raw transport SQL aliases, current delivery/status
documentation and a paired immutable GLP-1 child dependency/lock update.
Retained CLI and source transport failure scenarios were recorded before edits.
Only the raw transport module changes production behavior; accepted databases,
source producer and encounter/return transformations remain unchanged.
Historical private acceptance is not reissued for the changed transport.
Current qualification and delivery live in docs/CURRENT_STATE.md; child clinical
readiness remains false and monolith adoption remains separately owned.

The owner approved relocating trusted encounter/return readers and the generic
return quality report upstream, qualifying the standalone GLP-1 child and
reconciling issues #22/#6. The relocated implementations retain their original
AST behavior after import routing and Ruff formatting. Installed synthetic
readers and the GLP-1 key audit/BMI/policy/CLI checks passed. Original private
source-access artifacts were independently authenticated without rerunning
their completed queries. The monolith has a separately owned active
qualification branch; preserve it and deliver compatibility imports as a patch.
Clinical study readiness and activation remain downstream gates.

The owner approved worker lifetime recovery through the upstream acceptance,
publication and installed-reader endpoint, while downstream work proceeds
independently. Production and independent validation now use bounded single-job
spawned executors, including the one-worker route. A result is exposed only after
its executor joins; submitted work is drained on failure or iterator closure.
Native lifecycle events supplement the existing resource observations. Locally
defined progress callbacks remain in the controller and are not pickled.
Conservative component invalidation is preserved: current installed/private
evidence is required after the shared scheduler change. Historical failed
attempts remain immutable and unaccepted. The underlying native allocation
mechanism is UNCONFIRMED. Fresh full private acceptance at `0bb9c905655d` passed;
PR #24 merged at `9159e59ff7d9`, and the authenticated merged installed-package
handoff was delivered. Downstream adoption remains separately owned.

A read-only selected-patient diagnosis/lab/procedure history projection now preserves
all catalog-matched raw rows across encounters and an explicit no-match marker.
It requires an exact one-index-per-patient key relation and declared catalog
domain, retaining dates, precision, codes, values, units and source-file
provenance without T2D classification or a clinical negative. Synthetic
cross-encounter and fail-closed tests pass; D-1 timing, terminology, capture
and clinical policy remain downstream gates. The procedure domain is raw
candidate evidence only; its narrow CPT concept is not the legacy NIV/IMV
phenotype.
A second entrypoint reads an explicit set of catalog elements in one pass,
deduplicating overlapping memberships and failing on missing, ambiguous or
duplicate requests. This supports downstream transport of all preserved
ventilation-code candidates without changing the canonical product or declaring
any observed clinical negative.
An encounter-grain candidate-set projection now streams raw catalog-matched
diagnosis, procedure or lab records for every caller-supplied exact encounter
key while allowing repeated patients. An unmatched key yields one explicit
marker, not a clinical negative. The route retains source date, precision,
code and file provenance; overlap membership is deduplicated. Synthetic
repeated-patient, absence, duplicate-record and exact-key checks pass. It
does not choose context exclusions, same-day order or a patient index.
It now carries each raw record's deduplicated matched catalog-element IDs;
overlapping membership rows cannot multiply records or hide which declared
concept matched. Synthetic union and absence fixtures pass. Catalog membership
remains candidate provenance rather than clinical validation.
The owner accepted a calendar-date GLP-1 abstract phenotype and prohibited
all email sending. A new read-only candidate source projection keeps raw
arterial values, units, normalized source codes and linkage identifiers at the exact original
patient/encounter key; it fails on conflicting date-only starts or undated
arterial candidates. Synthetic tests pass. It does not accept a population,
normalize clinical gas values, or produce a report.
A read-only selected-patient vital projection now preserves every catalog-
matched raw record across encounters and marks patients with no match. Its
synthetic checks pass. It has no BMI hierarchy, unit normalization or index-day
clinical role; no accepted private BMI parent or abstract estimate results.
The owner approved a separately labeled coded ingredient-record descriptor on
2026-09-25. A downstream historical-scope audit found GLP-1 catalog matches
only in the ingredient-named export family, not confirmed orders. The
production file has the full historical medication schema; its name does not
establish event role. Source-role, terminology, date and capture review remain
open, and no email contact is permitted.
A bulk candidate projection now takes a caller-selected one-index-per-patient
relation, validates exact keys and source starts, scans gas membership once,
streams raw encounter candidates and drops temporary tables on exit. Eighteen
focused single/bulk tests pass. A one-run 200-index/100,200-membership-row
synthetic comparison matched the single-key results in 0.020 versus 1.846
seconds; it excludes trust hashing and is not private-scale validation.
The same bulk core now exposes an encounter-grain route for repeated candidate
encounters before choosing one patient index. It requires unique exact
patient/encounter pairs but does not require patient uniqueness; the original
selected-index route still does. Synthetic repeated-patient, duplicate-pair
and cleanup fixtures pass. Neither route chooses the clinical candidate pool
or accepts the source.
A separate candidate calendar-field projection now builds one temporary row
per valid original encounter key from all source encounter rows, joins
patient birth-year evidence, and records missing or conflicting starts,
encounter types and birth years without choosing a value arbitrarily.
It counts invalid encounter-key rows and returns aggregate QA. Synthetic
read-only, conflict, empty and rollback checks pass. Adult/type/context
eligibility and age interpretation remain downstream study decisions.
A one-run 200,000-encounter/100,000-patient in-memory synthetic build under a
512 MB DuckDB limit took 0.127 seconds; this excludes canonical-source
verification and is not a private runtime measurement.
Two owner-only aggregate historical-patient-scope audits completed in 3.6 and
3.9 minutes. The second independently reproduced the first source-field and
descriptor categories, found every historical exact index key present, and
found concordant source date, encounter type and historical age proxy at those
keys. Age-18 boundary cases were present. Both runs used the same stable
source identities and mode-0600 receipt read-back. They do not cover extra
source patients, clinical gas qualification or new patient-index selection.
A separate source-wide aggregate sizing audit completed in 2.57 minutes on the
canonical encounter and patient tables, with stable source identity, no
remaining scratch and mode-0600 private receipt read-back. All observed
encounter starts were parseable date-only values; a minority of raw rows had
an in-scope type hint. Its approximate all-key estimate exceeded the raw row
count and is only an engineering capacity hint. Test scoped candidate staging
before full-source materialization; no cohort or source has been accepted.
A candidate type-hint key staging helper now preserves exact hinted keys and
requires rejoining all their source encounter rows before field consensus.
Synthetic mixed-type and read-only checks pass. An owner-only full-source
scoped projection completed in 5.13 minutes with reconciled exact hinted and
projected keys, stable input identity, empty scratch and mode-0600 private
receipt read-back. Duplicate rows and nonzero conflicting start dates were
surfaced in the broader source population. Do not select an index from an
unresolved start; no type, adult or context rule has been approved.
A separate owner-only aggregate start-conflict audit reconciled exactly to the
scoped projection in 3.39 minutes, with stable source identity, empty scratch
and mode-0600 receipt read-back. Conflicting starts span several day ranges,
often with more than two source rows, and each conflicting key had one observed
`source_id` value. This does not identify a correct start; retain uncertainty
until an explicit scientific source/index policy is approved.
A packaged type-hint candidate API now composes key staging with an all-row
rejoin and the existing calendar field projection. It validates scoped counts
before publishing its temporary output and removes its key/view stages on
exit. Sixteen affected synthetic/read-only tests pass, including mixed-type
preservation and prior-output rollback. An owner-only full-source packaged-API
run completed in 5.69 minutes and matched every aggregate QA field from the
prior manual scoped projection. Stable source identity, mode-0600 receipt
read-back and empty scratch passed. This is aggregate API parity only; source
acceptance remains open.
An owner-only cross-repository historical-key coverage audit completed in
1.43 minutes using the packaged type-hint key relation and downstream
aggregate reconciliation helper. Every authenticated historical exact index
key was retained, with stable canonical/historical identities, empty scratch
and mode-0600 receipt read-back. This does not accept extra source patients,
new index selection, exclusions or clinical evidence.
The aggregate candidate capability audit now also reports arterial numeric,
unit, specimen and panel-field capture plus same-day linkage groups. These are
source-mapping diagnostics, not clinically validated gas pairs.
A separate fixed-category gas-policy audit now inventories catalog-matched
arterial key/date completeness, normalized unit and specimen classes, numeric
ranges and same-day specimen/panel group multiplicity. Focused synthetic tests
pass. It returns no raw labels or keys and does not approve clinical mapping.
An owner-only first attempt exceeded a 3 GiB DuckDB query limit. A bounded
6 GiB retry revealed repeated large source joins and was stopped before it
produced a receipt. The audit now materializes the matched candidate set once
in temporary tables and cleans them on exit. An owner-only run at `f598ab6`
then completed in 1,394.25 seconds
with stable input identities and mode-0600 read-back. It exposed the draft
ISO-only date-check error against observed compact `YYYYMMDD` source dates;
specimen and specimen/panel link IDs were absent in the catalog-matched
candidates. The parser, batch start check and audit now accept both observed
date-only forms. Fixed unit-label hints include UCUM `mm[Hg]` and `[pH]`.
A corrected owner-only audit at `3844ea0` found no invalid candidate dates,
confirmed absent specimen/sample-link IDs, and passed stable source identity
and mode-0600 receipt read-back. Separate owner-only fixed-category checks
found exact configured arterial LOINC membership with source-code agreement
for every candidate and UCUM `[pH]` on all source-code pH rows. These are
review inputs, not source or clinical-policy acceptance; no linked-pH or
report claim follows.
Owner decision on 2026-09-24 supersedes the earlier timestamp-acquisition
plan: day precision is fixed, the missing times cannot be obtained, and email
contact is prohibited. The downstream patient-level abstract now uses the
accepted D/D+1 first-testing-date PaCO2 rule, with pH separately labeled and
recorded prior orders descriptive. Earlier source-contact and timestamp-source
notes below are historical. Population/source and report-science acceptance
remain open.

Reuse accepted transformations; reconcile incompatible source projections before
another private build. Owner approved the one-time authenticated companion import
and targeted audit gates on 2026-09-20. See NEXT_STEPS.md. Publish two
encounter-grain Parquet products with evidence, dictionary, manifest and QA.
Move study analysis without claiming its known scientific defects are repaired.
For the revised patient-level abstract, use the owner-approved D/D+1
calendar-date rule and retain the historical timed selector only for
reproduction. The source-population interface remains a separate gate.

## State
The encounter split is merged: upstream `main` includes postmerge validation
hardening at `cae58a2`, and downstream `master` includes strict consumer merge
`c2302cb`.
RESEARCH FAST was physically absent at the last disk check; private work uses
an encrypted fallback volume. The historical private bundle remains immutable.

## Done
2026-12-06 — The mortality v2 source, CLI, independently frozen synthetic
oracle, manifest-pinned reader and installed-wheel readback were implemented.
A governed candidate exceeded its 2 GiB cap during ordered patient aggregation.
The revised patient-partitioned classifier and report passed an independently
checked 250,000-patient synthetic stress run with a 128 MiB DuckDB limit. The
authorized private reconciliation completed under the original cap. Independent
readback verified its report inventory and reconciled both accepted variants.
The investigator packet and input identities remain external. Both hosted CI
jobs, the 602-test local suite, and installed reader gates passed. Empirical
conflict adjudication and formal study adoption require investigator decisions.

Implementation, 10 focused encounter checks, relocated GLP-1 fixtures, bounded
review, lint/format and layout checks complete. All 92 extracted legacy
function/class ASTs match their accepted originals. Reference port untouched.

## Now
2026-10-03 report-preservation follow-up: the owner authorized push and merge.
The existing encounter closeout E2E reproduced the report-overwrite failure
before implementation. Its extended complete synthetic CLI workflows now pass
for successful and failed reports, nested and external paths, and reruns with
reused or fresh work directories. Exact report bytes and hashes are preserved.
The retained receipt readback and all 16 existing validation cases passed.
The five standard synthetic pipeline workflows and their artifact readback,
Ruff, touched-code formatting, locked dependencies and changed-document links
also passed. Hosted exact-head CI and merge state are recorded on the PR.
The maintained failure-report shape, linkage policy and cache format are
unchanged. The old dirty checkout has an authenticated external recovery snapshot;
already integrated hardening is preserved through the current main contracts.

2026-10-03: the integrated implementation at `0bb9c905655d` passed fresh full
private source staging, production, independent validation, global keys, exact
retained references, unchanged-input proof and acceptance seal. Native partition
birth/joined-exit proof, separate noneditable strict consumer, accepted-parent
joins, aggregate quality denominators and original-clock terminal composition
passed. Required publication-head CI passed, PR #24 merged at `9159e59ff7d9`,
and its implementation bytes matched the accepted candidate. The distinct
noneditable merged package/reader and installed smoke were authenticated.
The authorized handoff was delivered once and the completed monitor removed.
Downstream pinning/publication/study work remain downstream-owned.
Private receipts and all failed attempts remain external and preserved.

Historical preparation checkpoints below are superseded by this acceptance;
their blocked/pending statements apply to their recorded revision and stage.

Local comparator repair on 2026-10-02 replaces repeated bidirectional `EXCEPT ALL`
work with signed multiplicity aggregation over every declared canonical column.
The independent original monolithic oracle, schema, routing, source-byte and
reference checks remain unchanged. Failure modes preceded implementation;
execution E2E passed before and after the change, and product E2E plus Ruff pass.
E2E covers duplicate NULLs/special floating values and same-count NaN corruption.
This is synthetic local candidate evidence only. The source-stage component
identity changes; prior installed, CI and private receipts at `7275f77` remain
historical evidence for that revision. Current installed-pair/CI evidence,
full private canonical proof, measured performance, final acceptance and
publication remain pending. No scientific definition or interface changed.

The current closeout candidate is under review. Bounded parent availability and
normalized-summary checks retain exact rows, ranking, units, NULL semantics and
the existing report contract. Synthetic complete-product equivalence and
negative checks pass; current private prerequisites and final return acceptance
remain blocked. No publication is authorized by a synthetic or historical seal.
The original checkout, accepted products and failed attempts remain preserved.

2026-10-01: the owner selected the three-workstream preprocessing completion
plan: reconcile preserved local fixes, close the bounded calendar source API,
and finish return resource/private acceptance and upstream publication. A clean
integration candidate composes source PR #21 with return PR #24. The additive
raw transport retains unusable matched evidence; the strict gas API is preserved.
Resource limits are explicit and policy-bound. Local dirty work is preserved
with a verified external recovery snapshot. Historical cache/linkage hardening
is already integrated under the current contracts; only missing corrections are
ported. Public/current installed/private gates are still in progress. Acceptance
remains BLOCKED and the heartbeat remains PAUSED. No downstream study work is
counted as completed by this preprocessing closeout.

2026-09-30 source partition writer repair is under review on an isolated branch
from the frozen candidate. The prior full-size attempt was stopped with its
terminal and partial evidence retained externally. The new writer emits durable
partition events and reads counts from Parquet metadata. Installed candidate-pair
E2Es and current hosted CI passed for that writer candidate. A bounded full-size
diagnostic completed writing but failed the independent canonical verifier's
resource gate; all failed artifacts are retained outside the repository. A
bounded, independently routed exact verifier is now implemented locally with
red-before-green execution E2E, original global reference comparison, product
E2E and lock E2E passing. Current review, installed-wheel and hosted CI checks,
then a separately bounded full-size canonical proof, remain pending. No
redesigned product is accepted and rollout remains BLOCKED. Earlier entries
below describe the historical candidate state.

2026-09-29: the owner authorized the combined implementation, private acceptance
and ordered merges, superseding the earlier integration-only session limit.
Isolated branches start at upstream `d81a22b` and downstream `4a57843`.
Failure-first execution/consumer expectations are recorded upstream in
`docs/RETURN_EXECUTION_DESIGN.md`. Both pinned development environments are
ready. Implementation and bounded profiling are active; no redesigned product
is accepted and no final private run has started. Execute at High effort.

Current implementation checkpoint: strict return acceptance/schema/key verification,
bounded downstream reads, exact parent joins and aggregate reporting are implemented.
Synthetic reader/report E2E passes with corruption rejections and explicit nullable
state denominators. Source staging preserves exact typed rows; direct/staged six-table
comparisons pass. Real synthetic source and v2 parent validation, cold/warm
prerequisites, interrupted/resumed production, one/two workers and signed validation
checkpoint reuse pass together. Existing clinical partition E2E and 67 affected
return/parent regressions pass. These are development checks, not installed/private
acceptance. Noneditable installed reader, execution and full producer/consumer
E2Es now pass outside both checkouts on downstream's pinned Python, with retained
artifact readback. The existing installed encounter checks pass. Controller
publication/recovery E2E passes; full regression checks and the bounded staged
resource pilot are active. Private timings remain external. The final private
run has not started. Remaining: review, final installed candidate wheels, pilot
forecast, CI, final private acceptance and ordered rollout.

The following entries are historical checkpoints, not current release claims:

2026-09-29 bounded readmissions integration: base `c81650b`, accepted branch
`82d3bd5`, separate integration checkout. Current main encounter APIs, shared
receipt contract, coverage rules and cache format are preserved. Return parent
validation is isolated in its own module, with its existing failure fixtures.
The original sealed code and runtime remain available. Integration creates a
new package identity; original private acceptance does not transfer to it.
Public verification passed at integration commit `99b2a3a`: 492 pytest cases,
Ruff, format, lock and diff checks; both retained E2E runners and artifact
readback; noneditable wheel and existing consumer API/CLI smoke checks without
PYTHONPATH. All 19 upstream-added regressions ran. Documentation-only updates
follow that frozen source. Hosted CI is separate and is reported on the draft
PR. No private job is authorized in this session. See
docs/RETURN_INTEGRATION.md and docs/RETURN_ACCEPTANCE.md.

Historical merged-encounter checkpoint (predates return integration):
All pre-enrichment gates passed. Both legacy variants match authenticated
references across the complete 33/534-field contracts, with zero membership and
missingness differences. Canonical patient/composite-encounter linkage covers
every encounter, with zero demographic or anchor-day disagreements. Corrected
coverage recognizes both medication export families and distinguishes observed
spans from incomplete capture; observed spans do not prove continuous history.
The corrected private build completed both independent variants: FULL_DATA
2,662,675 and AFTER_EXCLUSION 833,476 encounter rows. It used a provenance-bound
recovery cache after earlier memory and file-proliferation failures; all failed
attempts and their artifacts remain preserved. Source/element joins, availability
and the wide output use bounded partitions without changing output semantics.
The full retained-reference comparison passed exact membership and all 33/534
field checks; the separate validator passed all bundle artifacts, schema, source
coverage, inventories and manifest hashes. Peak whole-process RSS was measured
at 7,404,158,976 bytes. The historical private receipt records the earlier
installed pair and gates; it predates the new shared acceptance contract and
cannot authorize the strengthened production reader without revalidation.
Parquet row order is unspecified; consumers explicitly sort by original keys.
Preserve all failed/superseded artifacts, older branches and dirty instructions.

## Next
Current handoff: publish this factual delivery/status reconciliation after
final-head CI and artifact checks, then synchronize primary upstream source
mirrors. PR28 and BMI pin adoption are complete. Finish any required interactive
Air authentication step; its actual result is recorded privately. Historical
source/configuration/runtime and data receipts remain immutable.

Use a fresh work directory and report for any future validation, preserving
earlier report bytes and receipts. Earlier local validation, coverage and cache
hardening is already integrated under the maintained contracts; original dirty
files and external recovery snapshots remain preserved.
The upstream return acceptance/publication/installed-reader endpoint is complete.
Downstream dependency pinning, publication and analysis are separate handoff work.

Historical merged-encounter follow-up:
Version-1.0 shared acceptance verification and validator report binding have
focused synthetic real-Parquet tests passing. Table-specific schema, QA null,
catalogue source-count, coverage/inventory availability, enumerated HBA1c/BMI
raw-triplet checks, linkage policies and cache fingerprints have mutation tests.
Fresh complete-linkage coverage and stronger private artifact validation passed
for both variants at merged upstream revision `cae58a2`. Downstream pins that
immutable revision. Its full and installed-pair CI passed, then a private
identity-bound engineering receipt and isolated installed production read
passed for both variants and companion evidence. Downstream PR #18 merged as
`c2302cb` with a Git tree identical to its tested head, and the installed read
passed again through a trust record bound to that merge. None of these gates
establishes the original GLP-1 scientific report.

## Open questions
The accepted source snapshot has date-only encounter starts and clinical events
across the preserved domains. The owner-approved D/D+1 revision supersedes the
previous timestamp-source search. No email contact is authorized. See
docs/GLP1_TIMESTAMP_SOURCE_GAP.md. The accepted bundle remains immutable.
An owner-only, path-free aggregate medication audit found that the accepted
raw export lacks order end and status fields, and the corresponding canonical
columns have no populated values. The source identity remained stable; its
mode-0600 receipt is outside Git. This separately blocks the original
documented no-active-order denominator from this snapshot.
Canonical source validated: 837 catalog elements including 303 source concepts.
Canonical compatibility capture uses corrected_v1 and earliest_per_setting;
its encounter population differs from the retained accepted reference.
The authenticated compatibility companion remains the population authority;
independent canonical-projection reconciliation is a separate gate. No new
scientific acceptance is claimed.
Merged upstream PR #21 proposes a separately accepted GLP-1 population
interface, potentially using the existing versioned read-only cohort-source
API without duplicating the canonical database. Its acceptance, source scope,
and any timed export remain UNCONFIRMED.
The draft now has a caller-trusted receipt verifier and read-only open boundary
that bind exact canonical database and sidecar bytes, metadata, required
elements and declared population gates. Its synthetic tamper test passed. No
private population receipt has been issued or accepted.
An aggregate candidate-population audit now classifies historical patient/index
key coverage, conflicting source start dates and start precision without
selecting an index or returning keys. Synthetic and read-only source tests pass;
the private acceptance gates remain open.
An owner-only run at audit revision `92fc880` passed historical key coverage,
matched the prior independent aggregate categories and kept input identities
stable. It took 164 seconds with approximately 3.51 GB peak RSS; the receipt
is mode 0600 and path-free. Source-scope and timing acceptance remain open.
The draft conflict audit now counts a missing start alongside an observed start
for the same original key as a conflict. The prior private conflict receipt was
made before this correction. An affected private aggregate rerun at `9e92e1f`
passed with stable input identities and unchanged conflict count. Its path-free
mode-0600 receipt is outside Git; source-scope, timing and scientific acceptance
remain open.
The draft source-scope inventory now summarizes canonical demographic presence,
five-domain observed records, event counts, observed spans and export-file
counts for the historical patient set. Synthetic and read-only source tests
pass. It does not establish continuous history or clinical negatives.
An owner-only scope inventory at `4ab72db` passed structural checks with stable
inputs: all historical patients have a canonical patient record, and all five
clinical domains have files and observed records. It took 7.61 seconds with
approximately 520 MB peak RSS. The receipt is path-free and mode 0600. Full
source-scope review, timing and scientific acceptance remain open.
The scope audit now fails on duplicate patient/domain observability, blank
patient keys, and reversed observed spans. At `f89f1d9`, an affected owner-only
rerun passed with stable input identities and unchanged aggregate inventory.
The first comparison script wrote a failed receipt because it compared a Python
tuple with a JSON list; its failed receipt is preserved. The corrected rerun
normalizes the aggregate representation, passed, and wrote a separate path-free
mode-0600 receipt outside Git. This remains structural evidence, not acceptance.
The existing `validate_cohort_source()` API passed a metadata/schema check on
the accepted snapshot at schema `1.0`; this is not a new population or timing
acceptance.
The draft source-capability audit now counts encounter-start, lab-event and
medication-start precision, parsed versus unparsed timestamp-labeled rows,
populated medication end/status fields and raw-header field presence from a
validated canonical connection. Thirteen focused capability/scope/population
tests plus Ruff pass. The owner closed timestamp-source acquisition;
calendar-date arterial provenance and clinical acceptance remain open.
The candidate capability audit is now available as a read-only CLI command
against a validated canonical product. It emits aggregate JSON only and marks
source acceptance and abstract readiness false. A command test uses
a synthetic canonical build. An owner-only accepted-snapshot run at `ab77abd`
completed in 162 seconds, with stable source identity, clean spill storage,
mode-0600 path-free receipt and date-only/absent medication-field findings
matching prior independent audits. The receipt remains outside Git. Neither
source nor scientific/report acceptance is established.
A path-free, mode-0600 header-only receipt now records two archived 2022 raw
TriNetX layouts. Encounter, lab and medication headers have date fields but no
separate time-of-day or medication end/status fields. No clinical values were
read, so this is historical source-layout context, not a current-source or
phenotype acceptance decision. No time-source acquisition is planned.
Earlier public-product and inquiry research is superseded by the owner's
fixed day-resolution decision. No emails may be sent. Historical source
capability screens remain evidence of the accepted snapshot only.
Draft header-only proposed-export triage now takes explicit encounter, lab and
medication CSV paths, reads only their headers, and returns path-free aggregate
field-presence counts with source/report acceptance false. Synthetic CLI tests
cover fixed output and path-free errors. This does not prove that any new
source contains actual clinical timestamps or order history.
The validated canonical-source capability audit now also separates included
catalog-matched arterial PaCO2 and pH candidate precision from all labs. It
counts each source record once even if membership has duplicate rows and does
not establish arterial provenance, index linkage or first-gas/pH pairing.
The audit fails closed if either arterial catalog element is absent; zero
observed candidates now means the catalog element was available to search.

## Working set
`encounters/acceptance.py`, validator report, focused acceptance tests and the
postmerge companion ticket; downstream reader and installed-pair gate.
