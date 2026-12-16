/**
 * CandidateDetail component tests (task AC2): all blocks render from the
 * BFF detail response - cutouts, light curve, catalog table, scores,
 * provenance, review bar - plus the EVIDENCE_STALE variant (Phase 1
 * spec section 7: confirm disabled + amber explanation).
 */

import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import CandidateDetail from "../components/CandidateDetail";
import type {
  CandidateDetailResponse,
  CandidateRecord,
  CatalogMatchRow,
  LightCurvePoint,
} from "../lib/types";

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
  return ["Gaia", "TwoMass", "AllWISE", "NED", "SIMBAD", "MPC"].map(
    (catalog) => ({
      catalog,
      release: "test",
      status: "NO_MATCH_WITHIN_COVERAGE",
      catalog_object_id: null,
      separation_arcsec: null,
      hypothesis: null,
      identity_tier: "NO_MATCH",
      posterior: 0.004,
    }),
  );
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

function stubDetailFetch(id: string, status: string) {
  const detail = makeDetail(id, status);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: unknown) => {
      const url = String(input);
      // Phase 2 Option C: ReviewActionBar fetches the session (role guard +
      // CSRF token). Route it to a reviewer session so the review bar behaves.
      if (url.includes("/api/v1/auth/session")) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({
            subject: "test-user",
            roles: ["reviewer"],
            csrf_token: "test-csrf-token",
            expires_at: "2027-01-01T00:00:00.000Z",
          }),
        } as unknown as Response;
      }
      return {
        ok: true,
        status: 200,
        headers: { get: (name: string) => (name === "etag" ? '"1"' : null) },
        json: async () => detail,
      } as unknown as Response;
    }),
  );
}

function renderDetail(id: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <CandidateDetail candidateId={id} />
    </QueryClientProvider>,
  );
}

describe("CandidateDetail", () => {
  it("renders every block for a PENDING_REVIEW candidate (AC2)", async () => {
    stubDetailFetch("candidate_2", "PENDING_REVIEW");
    renderDetail("candidate_2");

    await screen.findByTestId("candidate-detail");

    // Header: designation + status chip.
    expect(screen.getByTestId("candidate-designation")).toHaveTextContent(
      "ASTRA-2026-000002",
    );
    expect(screen.getByTestId("candidate-status")).toHaveTextContent(
      "PENDING_REVIEW",
    );

    // Cutouts: three inline SVG endpoints.
    expect(screen.getByTestId("cutout-triplet")).toBeInTheDocument();
    for (const kind of ["science", "reference", "difference"]) {
      expect(screen.getByTestId("cutout-" + kind)).toBeInTheDocument();
    }

    // Light curve container.
    expect(screen.getByTestId("lightcurve-chart")).toBeInTheDocument();

    // Catalog cross-match table: one row per catalog.
    expect(screen.getByTestId("catalog-match-table")).toBeInTheDocument();
    for (const catalog of ["Gaia", "TwoMass", "AllWISE", "NED", "SIMBAD", "MPC"]) {
      expect(
        screen.getByTestId("match-row-" + catalog),
      ).toBeInTheDocument();
    }

    // Scores + priority_inputs breakdown.
    expect(screen.getByTestId("score-explanation")).toBeInTheDocument();
    expect(screen.getByTestId("score-real_probability")).toHaveTextContent(
      "0.980",
    );
    expect(screen.getByTestId("priority-inputs")).toBeInTheDocument();
    expect(
      screen.getByTestId("priority-input-class_utility"),
    ).toBeInTheDocument();

    // Provenance timeline.
    expect(screen.getByTestId("provenance-timeline")).toBeInTheDocument();
    expect(screen.getByTestId("provenance-run_id")).toHaveTextContent(
      "6f2c1c9e-3f6a-5d1b-9c2e-8a7b6d5e4f30",
    );
    expect(screen.getByTestId("provenance-config_hash")).toBeInTheDocument();
    expect(screen.getByTestId("provenance-evidence_hash")).toBeInTheDocument();

    // Review action bar present (buttons exist; rationale gates them).
    expect(screen.getByTestId("review-action-bar")).toBeInTheDocument();
    expect(screen.getByTestId("confirm-button")).toBeInTheDocument();
    expect(screen.getByTestId("reject-button")).toBeInTheDocument();
  });

  it("disables review with an amber note for EVIDENCE_STALE (Phase 1 section 7)", async () => {
    stubDetailFetch("candidate_5", "EVIDENCE_STALE");
    renderDetail("candidate_5");

    await screen.findByTestId("candidate-detail");
    expect(screen.getByTestId("stale-banner")).toBeInTheDocument();
    expect(screen.getByTestId("review-disabled-note")).toBeInTheDocument();
    expect(screen.getByTestId("confirm-button")).toBeDisabled();
    expect(screen.getByTestId("reject-button")).toBeDisabled();
  });
});
