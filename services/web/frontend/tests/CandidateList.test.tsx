/**
 * CandidateList component tests (task AC2): renders 5 rows, row click
 * navigates to the detail screen, status filter refetches with the BFF
 * query param. fetch is stubbed - no network (task R13).
 */

import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import CandidateList from "../components/CandidateList";
import type { CandidateListResponse, CandidateSummary } from "../lib/types";

const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
    replace: vi.fn(),
    back: vi.fn(),
    prefetch: vi.fn(),
  }),
}));

function makeSummary(
  id: string,
  status: string,
  priority: number,
): CandidateSummary {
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

function stubFetch() {
  const fetchMock = vi.fn(async (input: unknown) => {
    const url = String(input);
    if (url.includes("status=PENDING_REVIEW")) {
      return jsonResponse(
        listResponse(ALL_FIVE.filter((c) => c.status === "PENDING_REVIEW")),
      );
    }
    return jsonResponse(listResponse(ALL_FIVE));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderList() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <CandidateList />
    </QueryClientProvider>,
  );
}

describe("CandidateList", () => {
  it("renders 5 rows with designation and status (AC2)", async () => {
    stubFetch();
    renderList();
    await screen.findByTestId("candidate-row-candidate_2");
    for (const candidate of ALL_FIVE) {
      expect(
        screen.getByTestId("candidate-row-" + candidate.candidate_id),
      ).toBeInTheDocument();
    }
    expect(screen.getByTestId("list-total")).toHaveTextContent("5 of 5");
  });

  it("clicking a row navigates to the candidate detail screen", async () => {
    const user = userEvent.setup();
    stubFetch();
    renderList();
    const row = await screen.findByTestId("candidate-row-candidate_2");
    await user.click(row);
    expect(pushMock).toHaveBeenCalledWith("/candidates/candidate_2");
  });

  it("filters by status through the BFF query param (AC2)", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch();
    renderList();
    await screen.findByTestId("candidate-row-candidate_1");

    await user.selectOptions(
      screen.getByTestId("status-filter"),
      "PENDING_REVIEW",
    );

    await waitFor(() => {
      expect(
        screen.queryByTestId("candidate-row-candidate_1"),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByTestId("candidate-row-candidate_4"),
      ).not.toBeInTheDocument();
    });
    expect(
      screen.getByTestId("candidate-row-candidate_2"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("candidate-row-candidate_3"),
    ).toBeInTheDocument();

    const calledWith = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(
      calledWith.some((url) => url.includes("status=PENDING_REVIEW")),
    ).toBe(true);
  });

  it("shows a visible error banner when the BFF fails (no silent failures)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: false,
        status: 500,
        headers: { get: () => null },
        json: async () => ({ code: "INTERNAL", detail: "boom" }),
      }) as unknown as Response),
    );
    renderList();
    await screen.findByTestId("candidate-list-error");
    expect(screen.getByTestId("candidate-list-error")).toHaveTextContent(
      "Could not load candidates",
    );
  });
});
