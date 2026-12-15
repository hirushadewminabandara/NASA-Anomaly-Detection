# services/triage — ASTRA triage / prioritization policy module

Phase 2 scaffold of the ASTRA pipeline (Autonomous Survey Triage, Review,
and Analysis). Takes one candidate assertion plus one cross-match result
and produces one triage decision:

- next state: `AUTO_CLOSED_KNOWN | ARTIFACT_CLOSED | PENDING_REVIEW |
  AUTO_CONFIRMED_UNIDENTIFIED | EVIDENCE_STALE | INCOMPLETE_EVIDENCE`
- priority score (0-1) and queue tier (`P0`-`P3`)
- exploration flag (5% stratified random / 1% sampled auto-rejects)
- a canonical-JSON + SHA-256 audit event describing the transition

Out of scope (task SCOPE): querying catalogs, reading pixels, computing
`known_object_probability` (cross-match owns it), persistence (Postgres),
Kafka publishing, API endpoints. The module is pure policy: same inputs,
same config, same clock in, byte-identical decision record out.

## Spec anchors

| Behavior | Source |
|---|---|
| Priority formula, penalties, P0-P3, exploration rates | parent `ASTRA_Implementation_Architecture.md` §3.6 |
| Eligibility conditions (identity, coverage, P(real), exposures/SNR, SSO screen) | parent §3.7 |
| Candidate state machine | parent §2.9, restricted to the Phase 1 states |
| `triage_state` / `review_actions` columns | parent §4.7 |
| EVIDENCE_STALE caps (3 attempts / 24 h), re-enrichment versioning | `PHASE1_SPECIFICATION.md` App. B.1 |
| Gate OFF (two pi_admin approvals + reason; no external reporting) | PHASE1_SPECIFICATION.md App. B.2 |
| Audit canonicalization (12 sig digits, half-even, NFC, sorted keys) | PHASE1_SPECIFICATION.md App. B.3 |
| Identity tier boundaries (0.10 / 0.90 / 0.995) | PHASE1_SPECIFICATION.md App. B.5 |
| Provisional weights; sum to 1.0 within 1e-9; owner recorded | PHASE1_SPECIFICATION.md App. B.6 |

## Install / run / test

Requires Python 3.11+ and `uv` (or any PEP 517 installer).

```powershell
cd "E:\AI PROJECT\NASA\services\triage"
uv sync --extra dev          # creates .venv, installs the package + pytest
uv run pytest -q             # full suite, no network, no external services
```

Plain-venv equivalent:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -q
```

## CLI

```powershell
uv run python -m triage --help
uv run python -m triage --config config.example.yaml `
    --candidate tests/fixtures/candidates/candidate_known_match.json `
    --crossmatch tests/fixtures/crossmatch/candidate_known_match.json
```

Emits the JSON decision record (including the hashed audit event) on
stdout. Configuration, record and gate errors exit 2 with a stderr
message — there is no silent threshold default after config failure
(parent §3.4: "policy version pinned"). `--now` fixes the timestamp for
deterministic replays. A `triage` console-script entry point is installed
with the package.

## Decision pipeline

`engine.decide()` runs, in order:

1. Load candidate + cross-match records (strict schema validation).
2. Load + validate policy config (all problems reported at once).
3. Build the gate context (Appendix B.2 re-checked at construction).
4. Evaluate the B.1 stale caps against `now`.
5. Apply the routing policy (`policy.decide_policy`, steps 1-10 below).
6. Validate the transition against the Phase 1 state machine.
7. Compute priority + queue tier.
8. Flag exploration samples.
9. Build the 16-field audit event, canonicalize, hash (App. B.3).

## Routing policy (`policy.py`)

Documented decision order; every step cites its spec anchor:

| # | Condition | Next state | Reason code |
|---|---|---|---|
| 1 | cross-match `evidence_state == EVIDENCE_STALE` | EVIDENCE_STALE | `EVIDENCE_STALE_TERMINAL` |
| 2 | B.1 stale caps reached (3 attempts / 24 h) | EVIDENCE_STALE | cap reason code |
| 3 | evidence state not COMPLETE | INCOMPLETE_EVIDENCE | `EVIDENCE_INCOMPLETE` |
| 4 | required queries not terminal | INCOMPLETE_EVIDENCE | `REQUIRED_QUERIES_NOT_TERMINAL` |
| 5 | Solar-system screen unavailable | INCOMPLETE_EVIDENCE | `SSO_SCREEN_UNAVAILABLE` |
| 6 | P(real) below `artifact_threshold` | ARTIFACT_CLOSED | `ARTIFACT_BELOW_THRESHOLD` |
| 7 | P_known >= 0.995 (+ `known_but_anomalous` route) | AUTO_CLOSED_KNOWN / PENDING_REVIEW | `KNOWN_AUTO_CLOSED` / `KNOWN_BUT_ANOMALOUS` |
| 8 | coverage utility below 0.80 floor | INCOMPLETE_EVIDENCE | `COVERAGE_BELOW_FLOOR` |
| 9 | eligible; gate ON / OFF | PENDING_REVIEW / AUTO_CONFIRMED_UNIDENTIFIED | `ELIGIBLE_GATE_ON` / `ELIGIBLE_GATE_OFF` |
| 10 | ineligible, complete evidence | PENDING_REVIEW (gate ON) / INCOMPLETE_EVIDENCE (gate OFF) | `INELIGIBLE_COMPLETE_EVIDENCE` / `INELIGIBLE_GATE_OFF` |

Step 10 gate-OFF routing is an AC1-driven interpretation: the parent §2.2
flow only sketches the gate-ON path; under the autonomous gate a candidate
that cannot be auto-confirmed returns to evidence collection rather than
waiting in a human queue the autonomous policy has not authorized
(recorded in TODO.md).

## Priority (`priority.py`)

```
priority = clip(w_A*A + w_C*C + w_R*R + w_U*U + w_F*F + w_E*E - penalties, 0, 1)
```

with the §3.6 weights `A=0.30, C=0.20, R=0.15, U=0.15, F=0.10, E=0.10`
(all config; must sum to 1.0 within 1e-9). A is the calibrated anomaly
score from the candidate record; C/R/U/F/E are a caller-supplied
`priority_inputs` block (parent §4.5 carries no fields for them — TODO.md
item 1). Priority is a ranking value, **not** a discovery probability.

Penalties (fixed order, all magnitudes config-chosen — §3.6 names the
penalties but fixes no amounts; recorded here per task R3):

| Penalty | Fires when | Default |
|---|---|---|
| `low_real_probability` | P(real) < 0.95 | 0.10 |
| `incomplete_coverage` | coverage utility < 0.80 | 0.10 |
| `stale_evidence` | B.1 caps fired | 0.20 |
| `crowded_field` | crowded-field ambiguity flag | 0.05 |
| `sso_screen_unavailable` | screen == SCREENING_UNAVAILABLE | 0.15 |

The artifact-closure cutoff (step 6 above) is likewise fixed by no
document: `penalties.artifact_threshold: 0.50` is a provisional config
choice (task R2), pending calibration-owner approval.

## Queue tiers (`queue_tier.py`)

`P0 >= 0.85`, `P1 0.70-0.85`, `P2 0.50-0.70`, `P3 < 0.50` (parent §3.6;
"initial queue-service objectives, not science truths"). Boundaries are
inclusive-lower (`>=`), come from config, and are applied once — the
priority is already clipped by `compute_priority`.

## Exploration (`exploration.py`)

- 5% stratified random of the review queue; 1% sampled auto-rejects of
  auto-closed candidates (§3.6). Rates and seed are config.
- Per-candidate flagging is hash-based (SHA-256 of seed + candidate_id
  mapped to [0,1)), so the 1% set is a strict subset of the 5% set and
  results are deterministic and order-independent.
- Cohort sampling stratifies by queue tier — §3.6 fixes the rates but not
  the strata variable (TODO.md item 7).

## Stale evidence (`stale.py`)

B.1 caps: 3 attempts / 24 h (provisional, configurable), evaluated
against `now` — not persisted. Caps apply to `QUERY_FAILED` and
`INCOMPLETE_EVIDENCE` states only; an already-`EVIDENCE_STALE` candidate
never re-fires. Re-enrichment mints a new assertion version (deterministic
uuid5 successor id, version + 1) instead of mutating the record.

## Gate (`gate.py`, Appendix B.2)

- ON: eligible candidates route to `PENDING_REVIEW`; never
  `AUTO_CONFIRMED_UNIDENTIFIED`.
- OFF: requires two independent `pi_admin` approvals plus a written
  reason — enforced at config load (raise) and re-checked at gate-context
  construction. Eligible candidates route to
  `AUTO_CONFIRMED_UNIDENTIFIED` with the approver list in the audit event.
- `external_reporting_permitted` is `False` on **every** decision record,
  gate state included: Phase 1 never permits external reporting, naming,
  registry submission, or a public discovery claim (B.2).

## Audit (`audit.py`)

One 16-field event per decision (`AUDIT_EVENT_FIELDS`), canonicalized per
App. B.3 (12 significant decimal digits, half-even, -0 normalized, sorted
keys, UTF-8 NFC, array order preserved, NaN/Infinity invalid) and hashed
with SHA-256. The hash covers the 16-field payload; `event_hash` is added
afterwards and never hashed itself.

## Config reference (`config.example.yaml`)

`policy_version`, `calibration_owner` (both required), `weights` (six,
sum 1.0 ± 1e-9), `auto_close_threshold` (0.995), `queue_boundaries`
(p0/p1/p2), `identity_tier_boundaries` (confirmed/probable/ambiguous),
`exploration` (review_rate/auto_reject_rate/seed), `stale_caps`
(max_attempts/max_age_hours), `penalties` (five magnitudes + two floors +
artifact_threshold), `eligibility` (six §3.7 thresholds), `gate`
(state/approvals/reason). Every section is required; `load_config`
reports **all** validation problems at once
(`ConfigValidationError`). `TriageConfig.config_hash` is the SHA-256 of
the canonicalized raw config and rides on every audit event.

## Design notes

- **stdlib frozen dataclasses, not pydantic** (task R11): every record is
  immutable after validation; all validation happens explicitly at load
  time (`load_config`, `load_candidate`, `load_crossmatch`) with complete
  error lists; decision records are serialized by the explicit App. B.3
  canonicalizer, not by a model dumper. Pydantic would add a runtime
  dependency for validation this module already performs by hand.
- Triage consumes cross-match output fields **as-is** (`known_object_
  probability`, `maximum_identity_tier`, `evidence_state`,
  `coverage_utility`, `solar_system_screen`) — no transformation; the
  cross-match service is the upstream owner (Phase 1 structural
  precedent).
- Every emitted transition is validated against the Phase 1 state machine
  (`ENRICHING -> next_state`) before the record is returned; invalid
  transitions raise `InvalidTransitionError`.

## Tests

`uv run pytest -q` runs the full suite offline: policy matrix (all nine
AC1 routing cases), priority formula + clipping + penalties, queue-tier
boundaries (0.85 / 0.70 / 0.50 / 0.49), state-machine legality, stale
caps + re-enrichment versioning, gate ON/OFF validation, exploration
determinism + 5%/1% rates at n=10,000, and end-to-end engine decisions
for all six fixtures including audit-hash reproducibility.

See `TODO.md` for the schema-gap ledger (real parent-schema gaps,
invented-field workarounds, deferred scope notes).