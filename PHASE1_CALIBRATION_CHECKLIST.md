# Phase 1 Calibration Checklist (Appendix B.6)

Every provisional threshold in the Phase 1 codebase needs astronomer
sign-off before production. Each row below records the module, the config
key, the current value, why it is provisional, what calibration data would
replace it, and a sign-off column. Values are transcribed from the
committed `config.example.yaml` of each module (nothing invented); rows
the module's config or TODO tags provisional are included even when the
config comment does not repeat the tag.

**Exclusion rule (task R5):** a threshold that is a parent §3.6/§3.7/§4.3
fixed value (e.g. the tier boundaries 0.10/0.90/0.995) is marked
"parent-fixed, not provisional" and excluded from the sign-off tables;
such values are listed in the per-module "parent-fixed" notes for
transparency only.

**Recorded calibration owners:** the triage and anomaly configs record
`calibration_owner: "H. Dewmina (provisional; astronomer approval required
before production)"`. crossmatch and diffextract record no owner field -
their rows need an assigned astronomer owner before sign-off.

Sign-off status per row: `____` = not yet reviewed.

## Crossmatch

Source: `services/crossmatch/config.example.yaml` (global comment: "Hypothesis
priors and q/n ratios are PROVISIONAL scaffold values; parent section 3.7
requires them to be learned and calibrated on held-out truth").

| Config key | Current value | Provisional reason | What calibrates it | Owner | Approved date |
|---|---|---|---|---|---|
| catalogs.gaia_dr4.q_over_n | 200.0 | Scaffold constant, bumped from 100 so a peak Gaia LR clears the CONFIRMED boundary (0.995) at the global known prior 0.03; "pending calibration (TODO.md)" | Source-specific q/n curves from held-out truth matches | Unassigned (astronomer required) | ____ |
| catalogs.twomass.q_over_n | 20.0 | Provisional scaffold constant | Held-out truth matches | Unassigned (astronomer required) | ____ |
| catalogs.allwise.q_over_n | 10.0 | Provisional scaffold constant | Held-out truth matches | Unassigned (astronomer required) | ____ |
| catalogs.ned.q_over_n | 2.0 | Provisional scaffold constant | Held-out truth matches | Unassigned (astronomer required) | ____ |
| catalogs.simbad.q_over_n | 2.0 | Provisional scaffold constant | Held-out truth matches | Unassigned (astronomer required) | ____ |
| catalogs.mpc.q_over_n | 5.0 | Provisional scaffold constant | Held-out truth matches | Unassigned (astronomer required) | ____ |
| hypothesis_priors.NO_COUNTERPART | 0.90 | "Parent section 3.7 hypothesis priors. PROVISIONAL: must be calibrated" | Learned priors from held-out truth set | Unassigned (astronomer required) | ____ |
| hypothesis_priors.CHANCE_ALIGNMENT | 0.045 | Scaffold-corrected value (1.005 rejected by validator); parent fixes no values | Learned priors | Unassigned (astronomer required) | ____ |
| hypothesis_priors.SAME_ASTROPHYSICAL_OBJECT | 0.02 | Provisional prior | Learned priors | Unassigned (astronomer required) | ____ |
| hypothesis_priors.KNOWN_TRANSIENT | 0.005 | Provisional prior | Learned priors | Unassigned (astronomer required) | ____ |
| hypothesis_priors.HOST_OR_RELATED_OBJECT | 0.02 | Provisional prior | Learned priors | Unassigned (astronomer required) | ____ |
| hypothesis_priors.FOREGROUND_BACKGROUND | 0.005 | Provisional prior | Learned priors | Unassigned (astronomer required) | ____ |
| hypothesis_priors.KNOWN_SOLAR_SYSTEM_OBJECT | 0.005 | Provisional prior | Learned priors | Unassigned (astronomer required) | ____ |
| dependency_groups.ir_pair.weight | 0.6 | "PROVISIONAL weights pending held-out fitting" (logit-space group combination, combine max) | Held-out fitting of correlated-source likelihoods | Unassigned (astronomer required) | ____ |
| epoch_propagation.tangent_plane_max_baseline_years | 10.0 | "Thresholds are provisional" (pending real proper motions) | Real proper-motion validation | Unassigned (astronomer required) | ____ |
| epoch_propagation.near_pole_abs_dec_deg | 80.0 | Provisional (tangent-plane validity bound) | Real proper-motion validation | Unassigned (astronomer required) | ____ |
| epoch_propagation.tangent_plane_max_shift_arcsec | 3600.0 | Provisional (1 degree of great-circle shift) | Real proper-motion validation | Unassigned (astronomer required) | ____ |
| epoch_propagation.parallax_significant_mas | 1.0 | Provisional | Real parallax validation | Unassigned (astronomer required) | ____ |
| epoch_propagation.parallax_significant_sigma | 10.0 | Provisional | Real parallax validation | Unassigned (astronomer required) | ____ |
| epoch_propagation.missing_pm_uncertainty_arcsec | 0.1 | Provisional default when a fixture omits proper motion | Real proper-motion uncertainties | Unassigned (astronomer required) | ____ |
| catalogs.mpc.ephemeris_sky_sigma_arcsec | 1.0 | "Provisional default ephemeris sky sigma when a fixture omits it" | Validated real ephemerides | Unassigned (astronomer required) | ____ |

Parent-fixed, excluded from sign-off (transparency only): tier boundaries
0.10/0.90/0.995 (parent §3.7 + Phase 1 Appendix B.5; "deliberately NOT
configurable"); `coverage_utility_floor` 0.80 (parent §3.7 condition 3);
MPC aperture clip `clip(5*sqrt(sig_ast^2 + sig_eph_sky^2) + sig_rate*dt, 5,
300)` - `aperture_min_arcsec` 5.0 / `aperture_max_arcsec` 300.0 mirror the
parent §3.7 formula; `epoch_propagation.j2000_mjd` 51544.5 is the exact J2000
epoch (definition, not a choice); per-catalog `coverage_weight` 1.0 is a
pre-registered information weight (config comment, not tagged provisional);
point/extended source radii are fixture-matching geometry, not thresholds.

## Triage

Source: `services/triage/config.example.yaml` (global comment: "Every value
here is provisional per PHASE1_SPECIFICATION.md Appendix B.6"; recorded
calibration owner: "H. Dewmina (provisional; astronomer approval required
before production)").

| Config key | Current value | Provisional reason | What calibrates it | Owner | Approved date |
|---|---|---|---|---|---|
| weights.anomaly | 0.30 | B.6: initial value pending calibration; must sum to 1.0 within 1e-9 | Calibration-owner review; held-out priority ranking data | H. Dewmina (provisional) | ____ |
| weights.class_utility | 0.20 | B.6 provisional | Same | H. Dewmina (provisional) | ____ |
| weights.rarity | 0.15 | B.6 provisional | Same | H. Dewmina (provisional) | ____ |
| weights.urgency | 0.15 | B.6 provisional | Same | H. Dewmina (provisional) | ____ |
| weights.feasibility | 0.10 | B.6 provisional | Same | H. Dewmina (provisional) | ____ |
| weights.evidence_quality | 0.10 | B.6 provisional | Same | H. Dewmina (provisional) | ____ |
| queue_boundaries.p0 | 0.85 | "Provisional queue-service objectives, not science truths (B.6)" | Queue-service objective review | H. Dewmina (provisional) | ____ |
| queue_boundaries.p1 | 0.70 | B.6 provisional | Same | H. Dewmina (provisional) | ____ |
| queue_boundaries.p2 | 0.50 | B.6 provisional | Same | H. Dewmina (provisional) | ____ |
| exploration.review_rate | 0.05 | Exploration reserve (§3.6 names 5%; config value is the service-policy tunable) | Queue-capacity review | H. Dewmina (provisional) | ____ |
| exploration.auto_reject_rate | 0.01 | Exploration reserve (§3.6 names 1%; config value is the service-policy tunable) | Queue-capacity review | H. Dewmina (provisional) | ____ |
| stale_caps.max_attempts | 3 | "Stale caps (Appendix B.1, provisional): 3 attempts / 24 hours" | Recovery-policy review (B.1) | H. Dewmina (provisional) | ____ |
| stale_caps.max_age_hours | 24 | B.1 provisional | Recovery-policy review (B.1) | H. Dewmina (provisional) | ____ |
| penalties.low_real_probability | 0.10 | "3.6 names them; magnitudes are config-chosen provisional" | Calibration-owner review of penalty magnitudes | H. Dewmina (provisional) | ____ |
| penalties.artifact_threshold | 0.50 | "ARTIFACT_CLOSED cutoff; parent fixes no number" | Calibration-owner review | H. Dewmina (provisional) | ____ |
| penalties.incomplete_coverage | 0.10 | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | ____ |
| penalties.stale_evidence | 0.20 | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | ____ |
| penalties.crowded_field | 0.05 | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | ____ |
| penalties.sso_screen_unavailable | 0.15 | Config-chosen provisional magnitude | Calibration-owner review | H. Dewmina (provisional) | ____ |

Parent-fixed, excluded from sign-off (transparency only):
`auto_close_threshold` 0.995 (parent §3.7 known-object boundary - the task
R5 row list names it, but the R5 exclusion rule applies: it is the parent's
fixed 0.995 boundary, not a config choice); `identity_tier_boundaries`
confirmed 0.995 / probable 0.90 / ambiguous 0.10 (recorded "for version pin
and for boundary-test parity" with crossmatch's parent tiers); the six
unidentified-eligibility thresholds `known_posterior_max` 0.10,
`real_probability_min` 0.95, `coverage_utility_min` 0.80,
`min_independent_exposures` 2, `min_snr_per_exposure` 5.0,
`min_combined_snr` 10.0 (all named by parent §3.7 conditions 1/3/4);
penalty floors `real_probability_floor` 0.95 and `coverage_utility_floor`
0.80 (the parent names these values; only the penalty magnitudes above are
config-chosen). The Phase 1 human gate is ON (Appendix B.2 - a policy
decision, not a numeric threshold; sign-off should confirm the gate stays
ON for Phase 1 exit).

## Anomaly

Source: `services/anomaly/config.example.yaml` (global comment: "PROVISIONAL
per Appendix B.6: calibration owner is 'H. Dewmina (provisional; astronomer
approval required before production)'").

| Config key | Current value | Provisional reason | What calibrates it | Owner | Approved date |
|---|---|---|---|---|---|
| conformal.alpha | 0.05 | Conformal risk-control level; B.6 provisional | Held-out calibration curves (conformal quantiles) | H. Dewmina (provisional) | ____ |
| feature_bounds.combined_snr | min 0.0, max 1000.0 | Scaffold bounds for distribution-shift abstention | Real feature distributions of the survey | H. Dewmina (provisional) | ____ |
| feature_bounds.sharpness | min 0.0, max 1.0 | Scaffold bounds | Real feature distributions | H. Dewmina (provisional) | ____ |
| feature_bounds.fwhm_arcsec | min 0.0, max 30.0 | Scaffold bounds | Real feature distributions | H. Dewmina (provisional) | ____ |
| feature_bounds.amplitude | min 0.0, max 10.0 | Scaffold bounds (integration synthesizes amplitude as log10(1+flux_njy) to fit) | Real feature distributions | H. Dewmina (provisional) | ____ |
| known_but_anomalous.density_threshold | 0.60 | Crowded-field tri-state threshold (task R8); scaffold | Real local-density statistics | H. Dewmina (provisional) | ____ |
| known_but_anomalous.known_probability_min | 0.995 | Config tags it "provisional; mirrors the parent section 3.6" auto-close boundary - sign-off confirms the MIRROR, not the value | Parent §3.6 boundary (fixed); mirror confirmation | H. Dewmina (provisional) | ____ |
| known_but_anomalous.anomaly_min | 0.50 | Scaffold gate for the known-but-anomalous flag | Calibration-owner review | H. Dewmina (provisional) | ____ |
| priority_inputs.class_utility | 0.5 | Scaffold default (§4.5 carries no fields for it - integration TODO gap-1) | Calibration-owner review | H. Dewmina (provisional) | ____ |
| priority_inputs.rarity | 0.5 | Scaffold default | Same | H. Dewmina (provisional) | ____ |
| priority_inputs.urgency | 0.5 | Scaffold default | Same | H. Dewmina (provisional) | ____ |
| priority_inputs.feasibility | 0.5 | Scaffold default | Same | H. Dewmina (provisional) | ____ |
| priority_inputs.evidence_quality | 0.5 | Scaffold default | Same | H. Dewmina (provisional) | ____ |

Non-numeric notes (no sign-off value): `score_semantics_version` pins the
score semantics string (ranking-only per parent §6.1 - `anomaly_score` is
never a discovery probability); model version strings pin the fixture
models; `engine.seed` and `engine.top_k` (3) are reproducibility/scaffold
parameters, not thresholds.

## Diffextract

Source: `services/diffextract/config.example.yaml` (global comment: "Every
threshold, version and constant lives here; nothing is hardcoded... Numeric
values are PROVISIONAL per [Appendix B.6]").

| Config key | Current value | Provisional reason | What calibrates it | Owner | Approved date |
|---|---|---|---|---|---|
| detection.snr_threshold | 5.0 | Nominal S/N; "production thresholds are [calibrated later]" (config comment) | Noise characterization + injection-recovery on real data | Unassigned (astronomer required) | ____ |
| detection.min_npixels | 3 | Scaffold | Noise characterization | Unassigned (astronomer required) | ____ |
| detection.max_npixels | 2000 | Scaffold | Source-size statistics | Unassigned (astronomer required) | ____ |
| detection.deblend_nlevels | 8 | Scaffold | Blend statistics | Unassigned (astronomer required) | ____ |
| detection.multi_scale_sigs | [1.0, 2.0] | Scaffold Gaussian scales (pixels) | PSF/seeing characterization | Unassigned (astronomer required) | ____ |
| detection.merge_radius_pix | 2.0 | Scaffold dedup radius across scales/polarities | PSF/seeing characterization | Unassigned (astronomer required) | ____ |
| registration.max_residual_arcsec | 0.5 | BAD_ASTROMETRY threshold (R2/R6); scaffold | Registration quality validation | Unassigned (astronomer required) | ____ |
| registration.max_shift_pix | 8.0 | Cap for the scipy-based shift; scaffold | Registration quality validation | Unassigned (astronomer required) | ____ |
| reference.sigma_clip_sigma | 3.0 | Sigma-clip stack parameters; scaffold | Real reference-stack statistics | Unassigned (astronomer required) | ____ |
| reference.sigma_clip_iterations | 5 | Scaffold | Real reference-stack statistics | Unassigned (astronomer required) | ____ |
| reference.contamination_fraction | 0.01 | Max clipped-pixel fraction before rejection; scaffold | Real reference-stack statistics | Unassigned (astronomer required) | ____ |
| differencing.psf_match_inflation | 0.10 | Scaffold kernel inflation | PSF-matching validation | Unassigned (astronomer required) | ____ |
| differencing.kernel_sigma_max | 6.0 | Gaussian kernel sigma cap (pixels); scaffold | PSF-matching validation | Unassigned (astronomer required) | ____ |
| differencing.kernel_size_factor | 6 | Kernel half-size = factor * sigma; scaffold | PSF-matching validation | Unassigned (astronomer required) | ____ |
| psf.science_sigma_pix | 2.0 | Scaffold PSF width estimate | Real PSF characterization | Unassigned (astronomer required) | ____ |
| psf.reference_sigma_pix | 2.0 | Scaffold PSF width estimate | Real PSF characterization | Unassigned (astronomer required) | ____ |
| psf.width_ratio_min | 0.80 | PSF_MISMATCH kernel width ratio bound (R6); scaffold | PSF-matching validation | Unassigned (astronomer required) | ____ |
| psf.width_ratio_max | 1.25 | Scaffold bound | PSF-matching validation | Unassigned (astronomer required) | ____ |
| photometry.aperture_radii_pix | [2.0, 3.0, 4.0, 5.0, 6.0] | Scaffold aperture set (R5) | Curve-of-growth on real PSFs | Unassigned (astronomer required) | ____ |
| photometry.small_aperture_pix | 3.0 | Scaffold | Curve-of-growth on real PSFs | Unassigned (astronomer required) | ____ |
| photometry.bg_inner_pix | 8.0 | Scaffold background annulus | Real sky statistics | Unassigned (astronomer required) | ____ |
| photometry.bg_outer_pix | 12.0 | Scaffold background annulus | Real sky statistics | Unassigned (astronomer required) | ____ |
| photometry.kron_factor | 2.5 | Scaffold Kron factor | Real source profiles | Unassigned (astronomer required) | ____ |
| photometry.limiting_sigma | 5.0 | Mirrors the parent §4.3 5-sigma limiting-flux formula; config tags it provisional globally - sign-off confirms the MIRROR, not the value | Parent §4.3 formula (fixed) | Unassigned (astronomer required) | ____ |
| photometry.adu_to_njy | 10.0 | "Provisional instrument scale" (config comment) | Real instrument calibration | Unassigned (astronomer required) | ____ |
| photometry.zeropoint_ab | 27.5 | Provisional instrument scale | Real instrument calibration | Unassigned (astronomer required) | ____ |
| quality.saturation_level_adu | 60000.0 | Default saturation level (ADU); scaffold | Real detector characterization | Unassigned (astronomer required) | ____ |
| quality.systematic_floor_arcsec | 0.01 | "Systematic astrometric floor... provisional" (config comment; §4.3) | Real astrometric validation | Unassigned (astronomer required) | ____ |
| injection_recovery.position_tolerance_pix | 1.0 | Validation tolerance; scaffold | Injection-recovery matrix on real data (§8.2) | Unassigned (astronomer required) | ____ |
| injection_recovery.flux_tolerance_fraction | 0.10 | Validation tolerance; scaffold | Injection-recovery matrix on real data (§8.2) | Unassigned (astronomer required) | ____ |

Parent-fixed, excluded from sign-off: HEALPix `nside` 64 with ring ordering
is a parameterization choice (the ordering is recorded as a TODO gap, not a
calibration item); `engine.seed`, module/version strings, and
`difference_sign: science_minus_reference` are reproducibility/contract
constants, not thresholds.

## Integration

Source: `services/integration/config.example.yaml` (global comment: "every
threshold, version and boundary stays inside each sibling module's
config... wiring overrides below - no threshold is redefined anywhere").
The harness defines NO independent science thresholds; its rows are scope
notes for the signer's awareness, not sign-off values.

| Item | Current value | Why it matters | What replaces it | Owner | Approved date |
|---|---|---|---|---|---|
| Scenario selection | `no_match_everywhere` (the only valid scenario) | All six catalogs answer NO_MATCH_WITHIN_COVERAGE; exercises the COMPLETE/NO_MATCH path only. Stress scenarios (query_failed, outside_footprint, masked_or_shallow, stale_snapshot, below_floor) were added in Phase 2 validation under `fixtures/catalogs/` | More scenarios as crossmatch truth data arrives | n/a (scope) | ____ |
| Synthesized model-fixture scores | real_probability 0.97, anomaly_score 0.85, ood_score 0.15 | Scenario values synthesized for the fixture models (integration TODO deferred-3), NOT calibrated measurements | Real calibrated model outputs (Appendix B.6 sign-off first) | n/a (inherits anomaly owner) | ____ |
| Feature synthesis parameters | sharpness = axis-ratio proxy; fwhm_arcsec = 2 * a_arcsec; amplitude = log10(1 + flux_njy) | Documented bridge approximations to fit anomaly's configured feature bounds (integration TODO deferred-1) | Engineered features from the real feature pipeline | n/a (inherits anomaly owner) | ____ |

Reproducibility constants (no sign-off value): fixed run clock
`2026-12-16T00:00:00Z` (integration TODO deferred-9), engine seeds
20261215 (triage/anomaly/diffextract), pinned UUIDv5 namespaces and
candidate_id derivation (integration TODO gap-2).

## Sign-off block

Reviewer name: ___________

Role: ___________  (astronomer / calibration owner)

Date: ___________

Statement: "I have reviewed the provisional thresholds above and approve
them for Phase 1 exit / request the following changes: ___"

Notes for the reviewer:
1. The recorded provisional calibration owner (triage + anomaly configs) is
   "H. Dewmina (provisional; astronomer approval required before
   production)" - this checklist is the instrument for that approval.
2. crossmatch and diffextract rows have NO recorded owner; assign one
   before sign-off.
3. The integration harness's synthesized model-fixture scores (0.97/0.85/
   0.15) are scenario values, not calibrated measurements (deferred-3) -
   they must not be read as evidence of model calibration.
4. Parent-fixed values (tier boundaries, §3.7 eligibility conditions, §4.3
   5-sigma formula, auto-close 0.995) are excluded from sign-off by the
   task R5 rule; they are listed in the per-module notes so the reviewer
   sees the full numeric surface.
