# Blind Science Validation Plan (parent §8.5)

**Purpose.** The plan for the **blind science validation** that COMPLETION_STATUS
§6 item 4 lists as human-only. It follows parent §8.5 ("Science validation
phase") and references the existing evidence in `PHASE1_VALIDATION_REPORT.md`
(§3 injection-recovery, §8 astronomer sign-off) and the §8.2 injection-recovery
design. **No real-data validation has been performed** — the Phase-1 injection
numbers are synthetic-scaffold evidence, not an accuracy claim about production
data (`PHASE1_VALIDATION_REPORT.md` §3).

This plan is a template to be executed by the science team; it freezes the
protocol **before** unblinding, per §8.5 step 1.

## 1. Objectives

- Measure the end-to-end detection + vetting chain's **precision, recall, and
  false-positive rate (FPR)** on real survey data with hidden truth labels.
- Measure **injection-recovery** performance on real data (§8.2 matrix), closing
  the gap left by the synthetic Phase-1 fixtures.
- Measure **reviewer agreement** and **model automation bias** in a dual-
  astronomer blind review (§8.5 step 3).
- Estimate **false negatives** from random rejects and measure **real operational
  prevalence** during shadow operations (§8.5 step 4).
- Produce the evidence the readiness review signs (§8.5 step 5).

## 2. Candidate sample (real data sources)

Per §8.5 steps 2–3, the sample combines:

| Source | Role | Truth holder |
|---|---|---|
| Roman simulation injections (independent) | detection + photometry recovery | injection generator (held) |
| TESS / Kepler transit injections | exoplanet track recovery | injection generator (held) |
| ZTF / Rubin **archival** candidates, hidden labels | blind archive pilot (§8.5 step 3) | archival truth set (held) |
| Held-out Kepler / TESS target set | blind archive pilot corroboration | held-out list (held) |
| Random-reject subset during shadow ops | false-negative estimation (§8.5 step 4) | none (observational) |

The sample is **pre-registered** (frozen science domains, truth sets, injection
grids, thresholds, confusion matrices, acceptance gates, and analysis code)
before any unblinding (§8.5 step 1).

## 3. Blinding procedure

- **Who holds truth:** an independent data/release manager (not on the review
  team) holds the truth labels and the injection manifest. Reviewers and the
  model team do **not** see labels during the pilot.
- **How selection is blinded:** candidates are presented with identifiers
  stripped of truth signal (no designation leaking the answer); the injection
  manifest is sealed until the analysis plan is frozen; the order of presentation
  is randomized so real and injected candidates are interleaved and
  indistinguishable.
- **Unblinding:** only after the analysis code is frozen and reviewer verdicts
  are recorded (§8.5 step 1 pre-registration; step 3 pilot).

## 4. Metrics

- **Precision / recall / FPR** of the detection + vetting chain against the
  hidden truth set (confusion matrix pre-registered).
- **Injection recovery** on real data: position error (px), flux error (%),
  recovery rate — the §8.2 matrix. (Phase-1 synthetic baseline for reference
  only: point source 0.0366 px / 2.57% / 100%; extended 0.0766 px / 2.02% / 100%,
  `PHASE1_VALIDATION_REPORT.md` §3; tolerances position 1.0 px / flux 0.10 are
  provisional — see the calibration sign-off package.)
- **Reviewer agreement** (inter-annotator agreement between the two astronomers)
  and **model automation bias** (rate at which reviewers defer to the model
  against truth) — §8.5 step 3.
- **False-negative estimate** from the random-reject subset and **real
  operational prevalence** during shadow operations — §8.5 step 4.

## 5. Sample size

Determined at pre-registration from the target precision/recall confidence
intervals and the expected prevalence. The plan must state, before unblinding:
the number of injected sources per type, the number of archival candidates, the
number of random rejects sampled, and the shadow-operations duration (**at least
30 days plus a representative cadence cycle**, §8.5 step 4). The sample size is
frozen in the pre-registration document.

## 6. Analysis plan

Frozen before unblinding (§8.5 step 1):
1. Build the confusion matrix from reviewer verdicts + model dispositions vs
   the sealed truth set.
2. Compute precision / recall / FPR with confidence intervals.
3. Compute injection-recovery distributions (position, flux, recovery rate) per
   source type against the §8.2 tolerances.
4. Compute inter-annotator agreement + automation-bias rates.
5. Compare against the classical baseline and upstream products (§8.5 step 2).
6. No post-hoc threshold changes: any threshold touched during analysis is
   recorded and the affected metrics recomputed under the frozen values.

## 7. Acceptance criteria

- Pre-registered precision / recall / FPR gates are met on the blind sample.
- Injection-recovery meets the §8.2 tolerances on **real** data (the synthetic
  Phase-1 numbers do not satisfy this).
- Reviewer agreement and automation bias are within pre-registered bounds.
- Shadow operations run ≥ 30 days + one cadence cycle with no autonomous
  discovery reporting (§8.5 step 4).
- **Hard gate:** failure returns to implementation; **there is no schedule-based
  waiver** (§8.5 step 5).

## 8. Roles

| Role | Responsibility |
|---|---|
| Science lead | Owns the pre-registration + acceptance gates |
| ML lead | Owns model dispositions + automation-bias measurement |
| Independent data/release manager | Holds truth labels + injection manifest (blinding) |
| Two astronomers (dual review) | Blind candidate review (§8.5 step 3) |
| SRE | Shadow-operations telemetry + prevalence |
| Security | Provenance / audit integrity of the validation |
| PI | Final readiness sign-off (§8.5 step 5) |

## 9. Sign-off block

The readiness review (§8.5 step 5) signs the **exact evaluation / model / data /
config hashes**.

| Field | Value |
|---|---|
| Science lead | __________ (date: ____ ) |
| ML lead | __________ (date: ____ ) |
| SRE | __________ (date: ____ ) |
| Security | __________ (date: ____ ) |
| PI | __________ (date: ____ ) |
| Evaluation hash | __________ |
| Model hash | __________ |
| Data hash | __________ |
| Config hash | __________ |

**Statement:** "The blind science validation described above was executed per the
frozen pre-registration, the acceptance criteria were met / not met, and the
exact evaluation/model/data/config hashes above are the signed evidence."

*Reference: parent §8.5 (science validation phase), §8.2 (injection-recovery
design), §8.6; `PHASE1_VALIDATION_REPORT.md` §3 (synthetic injection-recovery),
§8 (astronomer sign-off — PENDING, points at the calibration checklist);
`CALIBRATION_SIGNOFF_PACKAGE.md` (provisional tolerances).*