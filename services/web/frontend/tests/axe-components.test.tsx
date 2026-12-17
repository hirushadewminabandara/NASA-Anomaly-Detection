/**
 * Component-level WCAG 2.1 AA audit (Phase 2 Tract 3): jest-axe against
 * every web component with representative props. Target tags per parent
 * 11.d: wcag2a, wcag2aa, wcag21aa. No rules are disabled - violations
 * are logged (audit trail for PHASE2_WCAG_AUDIT.md) and asserted empty.
 *
 * Fixtures are copied verbatim from the type-checked component tests
 * (CandidateList.test.tsx / CandidateDetail.test.tsx) so the axe run
 * exercises the same rendered DOM as the functional tests.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { axe } from "jest-axe";
import type { ReactElement } from "react";

import AuthBar from "../components/AuthBar";
import CandidateDetail from "../components/CandidateDetail";
import CandidateList from "../components/CandidateList";
import CatalogMatchTable from "../components/CatalogMatchTable";
import CutoutTriplet from "../components/CutoutTriplet";
import LightCurveChart from "../components/LightCurveChart";
import ProvenanceTimeline from "../components/ProvenanceTimeline";
import ReviewActionBar from "../components/ReviewActionBar";
import ScoreExplanation from "../components/ScoreExplanation";
import type {
  CandidateDetailResponse,
  CandidateListResponse,
  CandidateRecord,
  CandidateSummary,
  CatalogMatchRow,
  LightCurvePoint,
  PriorityInputs,
  Provenance,
  Scores,
} from "../lib/types";

// CandidateList navigates via useRouter - mock next/navigation (same as
// CandidateList.test.tsx).
const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
    replace: vi.fn(),
    back: vi.fn(),
    prefetch: vi.fn(),
  }),
}));

const TAGS = ["wcag2a", "wcag2aa", "wcag21aa"];

/** Run axe, log the exact rules/nodes for the audit record, assert empty. */
async function auditAxe(container: HTMLElement, name: string): Promise<void> {
  const results = await axe(container, { runOnly: { type: "tag", values: TAGS } });
  if (results.violations.length > 0) {
    console.log(
      `[axe-baseline] ${name}: ` +
        JSON.stringify(
          results.violations.map((v) => ({
            rule: v.id,
            impact: v.impact,
            nodes: v.nodes.length,
            targets: v.nodes.map((n) => n.target).slice(0, 3),
          })),
        ),
    );
  }
  expect(results.violations, `${name}: axe violations (wcag2a/aa/21aa)`).toEqual([]);
}

function renderWithQuery(ui: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

// ---- fixtures (verbatim from the type-checked component tests) ----------

function makeSummary(id: string, status: string, priority: number): CandidateSummary {
  return {
    candidate_id: id,
    internal_designation: "ASTRA-2026-00000" + id.slice(-1),
    status,
    position: { ra_icrs_deg: 150.1234, dec_icrs_deg: 2.2148 },
    scores: { priority, anomaly_score: 0.5, real_probability: 0.9 },
    maximum_identity_tier: "NO_MATCH",
    evidence_state: "COMPLETE",
    survey: "ROMAN_SIMULATED",
    created_at: "2026-12-14T09:31:22.180Z",
    queue_tier: "P3",
    entity_version: 1,
  };
}

const ALL_FIVE: CandidateSummary[] = [
  makeSummary("candidate_1", "AUTO_CLOSED_KNOWN", 0.12),
  makeSummary("candidate_2", "PENDING_REVIEW", 0.91),
  makeSummary("candidate_3", "PENDING_REVIEW", 0.31),
  makeSummary("candidate_4", "ARTIFACT_CLOSED", 0.15),
  makeSummary("candidate_5", "EVIDENCE_STALE", 0.45),
];

function listResponse(items: CandidateSummary[]): CandidateListResponse {
  return {
    items,
    data: items,
    next_cursor: null,
    total: items.length,
    page: { next_cursor: null, limit: 200, filter_hash: "testhash0000" },
  };
}

function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    headers: { get: () => null },
    json: async () => body,
  } as unknown as Response;
}

function makeCandidate(id: string, status: string): CandidateRecord {
  const evidenceHash = "a".repeat(64);
  return {
    schema_version: "astra.candidate.v1",
    candidate_id: id,
    object_id: null,
    assertion_version: 1,
    internal_designation: "ASTRA-2026-00000" + id.slice(-1),
    status,
    position: {
      ra_icrs_deg: 150.2456,
      dec_icrs_deg: 2.0871,
      covariance_arcsec2: [0.0025, 0.0002, 0.0021],
      epoch_mjd_tdb: 61021.402,
      healpix_nside64: 23787,
    },
    detection_summary: {
      survey: "ROMAN_SIMULATED",
      filters: ["F158", "F184"],
      independent_exposures: 3,
      snr_by_exposure: [7.2, 8.8, 6.5],
      combined_snr: 21.0,
      negative_residual: false,
      quality_flags: [],
    },
    crossmatch: {
      maximum_identity_tier: "NO_MATCH",
      known_object_probability: 0.031,
      coverage_utility: 0.93,
      required_queries_terminal: true,
      solar_system_screen: "SCREENED_CLEAR",
      evidence_state: "COMPLETE",
      catalog_results: [],
    },
    scores: {
      real_probability: 0.98,
      anomaly_score: 0.95,
      ood_score: 0.87,
      priority: 0.91,
      score_semantics_version: "triage-policy-2026.12.1",
    },
    provisional_classification: {
      label: "UNKNOWN",
      conformal_set: ["UNKNOWN"],
      confidence: 0.33,
      abstained: true,
      model_uri: "models:/provisional-classifier/deferred",
    },
    evidence: {
      evidence_hash: evidenceHash,
      evidence_complete: true,
      cutout_manifest_uri: "memory://astra-evidence/candidates/x/cutouts.json",
      feature_uri: "memory://astra-features/candidates/x/v1.parquet",
      replay_manifest_uri: "memory://astra-replay/candidates/x/v1.json",
    },
    provenance: {
      run_id: "6f2c1c9e-3f6a-5d1b-9c2e-8a7b6d5e4f30",
      code_commit: "b".repeat(40),
      container_digest: "sha256:" + "c".repeat(64),
      model_versions: {
        real_bogus: "rb-convnext-12",
        anomaly: "anomaly-stack-8",
        classifier: "lc-transformer-17",
      },
      policy_version: "triage-policy-2026.12.1",
    },
    review: {
      entity_version: 1,
      lease_expires_at: null,
      last_action: null,
      audit_cursor: "audit:0000000000008131",
    },
    created_at: "2026-12-14T09:31:22.182Z",
    updated_at: "2026-12-14T09:33:09.812Z",
    evidence_state: status === "EVIDENCE_STALE" ? "EVIDENCE_STALE" : "COMPLETE",
    evidence_retry_count: status === "EVIDENCE_STALE" ? 3 : 0,
    evidence_last_attempt_at: "2026-12-14T09:32:00Z",
    evidence_stale_reason:
      status === "EVIDENCE_STALE"
        ? "retry cap reached (3 attempts); no terminal evidence within 24 h"
        : null,
    extension: {
      queue_tier: "P0",
      priority_inputs: {
        class_utility: 0.9,
        rarity: 0.85,
        urgency: 0.9,
        feasibility: 0.8,
        evidence_quality: 0.9,
      },
      config_hash: "d".repeat(64),
    },
  };
}

function makeMatches(): CatalogMatchRow[] {
  return ["Gaia", "TwoMass", "AllWISE", "NED", "SIMBAD", "MPC"].map((catalog) => ({
    catalog,
    release: "test",
    status: "NO_MATCH_WITHIN_COVERAGE",
    catalog_object_id: null,
    separation_arcsec: null,
    hypothesis: null,
    identity_tier: "NO_MATCH",
    posterior: 0.004,
  }));
}

function makeLightcurve(): LightCurvePoint[] {
  return Array.from({ length: 8 }, (_, i) => ({
    time_mjd: 61020 + i * 0.05,
    flux_njy: 120 - i,
    flux_err_njy: 3.5,
  }));
}

function makeDetail(id: string, status: string): CandidateDetailResponse {
  return {
    candidate: makeCandidate(id, status),
    matches: makeMatches(),
    crossmatch_result: null,
    lightcurve: makeLightcurve(),
    cutouts: {
      science: `/api/v1/candidates/${id}/cutouts/science`,
      reference: `/api/v1/candidates/${id}/cutouts/reference`,
      difference: `/api/v1/candidates/${id}/cutouts/difference`,
    },
  };
}

// Flat session shape the frontend components read (roles + csrf_token),
// matching the stub in CandidateDetail.test.tsx.
const SESSION = {
  subject: "test-user",
  roles: ["reviewer"],
  csrf_token: "test-csrf-token",
  expires_at: "2027-01-01T00:00:00.000Z",
};

function stubSessionFetch(): void {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: unknown) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/session")) {
        return jsonResponse(SESSION);
      }
      return {
        ok: false,
        status: 404,
        headers: { get: () => null },
        json: async () => ({ code: "NOT_FOUND", detail: "not found" }),
      } as unknown as Response;
    }),
  );
}

// ---- per-component audits -------------------------------------------------

describe("axe component audit (wcag2a/aa/21aa)", () => {
  it("CandidateList has no violations", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse(listResponse(ALL_FIVE))),
    );
    const { container } = renderWithQuery(<CandidateList />);
    await screen.findByTestId("candidate-row-candidate_2");
    await auditAxe(container, "CandidateList");
  });

  it("CandidateDetail has no violations", async () => {
    const detail = makeDetail("candidate_2", "PENDING_REVIEW");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: unknown) => {
        const url = String(input);
        if (url.includes("/api/v1/auth/session")) {
          return jsonResponse(SESSION);
        }
        return {
          ok: true,
          status: 200,
          headers: { get: (name: string) => (name === "etag" ? '"1"' : null) },
          json: async () => detail,
        } as unknown as Response;
      }),
    );
    const { container } = renderWithQuery(<CandidateDetail candidateId="candidate_2" />);
    await screen.findByTestId("candidate-detail");
    await auditAxe(container, "CandidateDetail");
  });

  it("CutoutTriplet has no violations", async () => {
    const { container } = renderWithQuery(
      <CutoutTriplet
        cutouts={{
          science: "/api/v1/candidates/candidate_2/cutouts/science",
          reference: "/api/v1/candidates/candidate_2/cutouts/reference",
          difference: "/api/v1/candidates/candidate_2/cutouts/difference",
        }}
      />,
    );
    await screen.findByTestId("cutout-science");
    await auditAxe(container, "CutoutTriplet");
  });

  it("LightCurveChart has no violations", async () => {
    const { container } = renderWithQuery(<LightCurveChart points={makeLightcurve()} />);
    await screen.findByTestId("lightcurve-chart");
    await auditAxe(container, "LightCurveChart");
  });

  it("CatalogMatchTable has no violations", async () => {
    const { container } = renderWithQuery(<CatalogMatchTable matches={makeMatches()} />);
    await screen.findByTestId("match-row-Gaia");
    await auditAxe(container, "CatalogMatchTable");
  });

  it("ScoreExplanation has no violations", async () => {
    const scores: Scores = {
      real_probability: 0.98,
      anomaly_score: 0.95,
      ood_score: 0.87,
      priority: 0.91,
      score_semantics_version: "triage-policy-2026.12.1",
    };
    const priorityInputs: PriorityInputs = {
      class_utility: 0.9,
      rarity: 0.85,
      urgency: 0.9,
      feasibility: 0.8,
      evidence_quality: 0.9,
    };
    const { container } = renderWithQuery(
      <ScoreExplanation
        scores={scores}
        priorityInputs={priorityInputs}
        queueTier="P0"
        semanticsVersion="triage-policy-2026.12.1"
      />,
    );
    await screen.findByTestId("queue-tier-chip");
    await auditAxe(container, "ScoreExplanation");
  });

  it("ProvenanceTimeline has no violations", async () => {
    const provenance: Provenance = {
      run_id: "6f2c1c9e-3f6a-5d1b-9c2e-8a7b6d5e4f30",
      code_commit: "b".repeat(40),
      container_digest: "sha256:" + "c".repeat(64),
      model_versions: {
        real_bogus: "rb-convnext-12",
        anomaly: "anomaly-stack-8",
        classifier: "lc-transformer-17",
      },
      policy_version: "triage-policy-2026.12.1",
    };
    const { container } = renderWithQuery(
      <ProvenanceTimeline
        provenance={provenance}
        configHash={"d".repeat(64)}
        evidenceHash={"a".repeat(64)}
        auditCursor="audit:0000000000008131"
      />,
    );
    await screen.findByTestId("provenance-run_id");
    await auditAxe(container, "ProvenanceTimeline");
  });

  it("ReviewActionBar has no violations", async () => {
    stubSessionFetch();
    const { container } = renderWithQuery(
      <ReviewActionBar candidateId="candidate_2" status="PENDING_REVIEW" etag={'"1"'} />,
    );
    await screen.findByTestId("review-action-bar");
    await auditAxe(container, "ReviewActionBar");
  });

  it("AuthBar has no violations", async () => {
    stubSessionFetch();
    const { container } = renderWithQuery(<AuthBar />);
    await screen.findByTestId("auth-logged-in");
    await auditAxe(container, "AuthBar");
  });
});