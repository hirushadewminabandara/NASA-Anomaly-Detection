# services/triage — TODO / schema-gap ledger

Every entry is categorized per the Phase 2 task: **real parent-schema gap** |
**deferred scope note** | **invented-field workaround**. Nothing here was
guessed into the code: fields the parent schemas do not carry are explicit
typed inputs or recorded gaps, per the task constraint "Do NOT invent
fields ... record it in services/triage/TODO.md".

Spec anchors: parent = ASTRA_Implementation_Architecture.md,
spec = PHASE1_SPECIFICATION.md.

## Real parent-schema gaps

1. **Priority inputs C/R/U/F/E absent from parent §4.5.** Section 3.6 names
   scientific class utility, rarity, urgency, follow-up feasibility and
   evidence quality as priority-formula inputs, but the §4.5 candidate
   record carries no fields for them. Triage consumes an explicit
   `priority_inputs` block supplied by the caller (models.PriorityInputs).
   Upstream (anomaly scoring / feature serving) must own these values.

2. **`known_but_anomalous` has no §4.5 field.** Section 3.6 mandates the
   route ("a separate known_but_anomalous flag may route unusual known
   objects to science review") but the schema does not carry it. Triage
   consumes an explicit boolean input on the candidate record; default
   false.

3. **`crowded_field_ambiguity` has no §4.5 field and no numeric
   definition.** Section 3.6 names crowded-field ambiguity as a priority
   penalty, but no document defines the flag or a threshold for it. Triage
   consumes an explicit boolean input; the penalty magnitude is a config
   choice (see item 5).

4. **Artifact-closure threshold is fixed by no document.** Section 2.9 has
   the ARTIFACT_CLOSED state and 3.6 names the P(real) penalty, but neither
   fixes a number. The config ships `penalties.artifact_threshold: 0.50`
   as a provisional choice (recorded in README.md per task R2). Calibration
   owner must approve before production.

5. **Penalty magnitudes are fixed by no document.** Section 3.6 names five
   penalties (P(real) < 0.95, incomplete coverage, stale evidence,
   crowded-field ambiguity, unavailable SSO screen) and the 0.95 / 0.80
   floors, but no penalty amounts. Config choices: 0.10 / 0.10 / 0.20 /
   0.05 / 0.15 (README.md records them). Provisional per Appendix B.6.

## Invented-field workarounds

None remaining. Items 6 and 7 were reclassified to deferred scope notes on
2026-12-15 during the Phase 1 pre-push check; see their entries under
"Deferred scope notes" and the audit-trail note at the end of this file.

## Deferred scope notes

6. **`ReenrichmentResult` field names (`assertion_id`,
   `supersedes_candidate_id`).** Phase 2 acceptance criteria require
   re-enrichment to create a new assertion version; parent §4.5 carries
   only `candidate_id` + `assertion_version`. The successor record uses
   `assertion_id` and `supersedes_candidate_id`; the identity is a
   deterministic uuid5 of (candidate_id, new version), so replays are
   stable. **Reclassified 2026-12-15: deferred scope note (present in
   §4.7, absent from the §4.5 example).** Both names exist in the parent
   §4.7 relational tables: `assertion_id` is the PRIMARY KEY of
   `candidate_assertions` (line 1168 at the time of the check, also
   referenced at lines 1185 and 1490) and `supersedes_candidate_id` is a
   column of `candidates` (line 1157, self-referencing FK). Verified
   during the Phase 1 pre-push check; not an invented field.

7. **Exploration strata variable.** Section 3.6 fixes the 5% / 1% rates but
   not what "stratified" stratifies by. The cohort sampler stratifies by
   queue tier (P0-P3). If calibration picks another strata variable
   (sky region, cadence, class), only `exploration.py` changes; rates and
   seed stay config-driven. **Reclassified 2026-12-15: deferred scope note
   (design choice).** How sampling stratifies is a design choice, not a
   schema field name; per the pre-push check rules, design choices are not
   invented-field workarounds.

8. **No persistence.** Decision records and audit events are emitted as
   JSON only. `triage_state` and `review_actions` (parent §4.7) are not
   written; `evidence_retry_count` / `evidence_last_attempt_at`
   (Phase 1 §4.2) are read from the candidate record but owned by the
   future persistence layer.

9. **No Kafka publishing.** The Phase 1 §4.1 topic
   `astra.triage.state.changed.v1` is defined but not emitted here; the
   decision record carries everything an outbox row would need
   (candidate_id, assertion_version, next_state, policy_version,
   config_hash, evidence_hash, audit event_hash).

10. **State machine limited to the Phase 1 set.** The full §2.9 machine
    continues past PENDING_REVIEW (IN_REVIEW, NEEDS_REREVIEW, NEEDS_FOLLOWUP,
    REJECTED, REPORT_DRAFT, APPROVED, SUBMITTING, ACKNOWLEDGED, FAILED,
    UNKNOWN). Those states belong to the review module; triage emits only
    transitions into the eight Phase 1 states.

11. **Per-transit S/N floor deferred (Appendix B.4).** The exoplanet transit
    track's per-transit S/N floor is Phase 2+ scope; triage consumes
    `detection_summary` (exposures, per-exposure and combined S/N) as-is
    and applies only the §3.7 condition-4 floors (2 exposures, S/N >= 5
    each, combined >= 10) from config.

12. **Dual `evidence_state` sources.** Phase 1 §4.2 puts the evidence
    fields on `triage_state`, while cross-match also emits
    `evidence_state` on its result. Triage consumes the cross-match value
    as-is (the task's structural precedent: services/crossmatch is the
    upstream); the candidate record's copy is advisory and not re-derived.

13. **State-name divergence: AUTO_CONFIRMED_UNIDENTIFIED vs
    CONFIRMED_UNIDENTIFIED.** Parent §2.9 names the confirmed state
    CONFIRMED_UNIDENTIFIED; Phase 1 §2.2 / B.2 and the Phase 2 task name
    it AUTO_CONFIRMED_UNIDENTIFIED (the autonomous, gate-OFF transition).
    Triage uses the Phase 1 spelling; the review module must reconcile when
    §2.9's full machine is implemented.

14. **Gate-OFF approvals are audit-only.** B.2 requires two independent
    pi_admin approvals plus a written reason; config load enforces this and
    the audit event carries the actor list. Full `review_actions`
    persistence (actor_subject, actor_role, rationale, idempotency_key per
    §4.7) is deferred with item 8.

## Resolved during the build (kept for the audit trail)

- `gate.state: ON` written bare in YAML parses as boolean `True` (YAML 1.1);
  the loader correctly rejects it. config.example.yaml and the policy
  fixtures quote the value: `state: "ON"`.
- **Gate-OFF ineligible routing.** A candidate with complete evidence that
  fails §3.7 eligibility has no parent-fixed destination. Under gate ON it
  queues for human review (PENDING_REVIEW). Under gate OFF (Appendix B.2)
  it returns to evidence collection (INCOMPLETE_EVIDENCE) because the
  autonomous policy has not authorized a human-queue wait. Required by the
  Phase 2 acceptance criterion "gate OFF valid approvals ineligible ->
  INCOMPLETE_EVIDENCE"; implemented in policy.py step 10 and recorded in
  README.md.
- **Pre-push reclassification (2026-12-15).** Items 6 and 7 moved from
  "invented-field workarounds" to "deferred scope notes". Verification:
  `assertion_id` and `supersedes_candidate_id` both appear in the parent
  §4.7 relational tables (`candidate_assertions` PRIMARY KEY; `candidates`
  column), and the exploration strata variable is a design choice, not a
  field name. Labeling only — no code or schema changed. Related: the
  parent §2.9 state-name note (added the same day) records the
  CONFIRMED_UNIDENTIFIED vs AUTO_CONFIRMED_UNIDENTIFIED distinction;
  item 13's divergence is now documented in the parent, and the review
  module still owns full reconciliation.