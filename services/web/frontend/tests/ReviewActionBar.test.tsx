/**
 * ReviewActionBar component tests (task AC2): submit disabled without a
 * valid rationale; POST carries If-Match + Idempotency-Key; 201 shows
 * the emerald success banner with the audit cursor; 409 shows the rose
 * error banner with the current state. fetch is stubbed - no network.
 */

import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import ReviewActionBar, {
  newIdempotencyKey,
} from "../components/ReviewActionBar";

const VALID_RATIONALE =
  "Visually inspected the difference cutout; clean residual.";
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function renderBar(
  status = "PENDING_REVIEW",
  etag = '"1"',
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ReviewActionBar
        candidateId="candidate_2"
        status={status}
        etag={etag}
      />
    </QueryClientProvider>,
  );
}

function stubPost(status: number, body: unknown) {
  const fetchMock = vi.fn(async () => {
    return {
      ok: status >= 200 && status < 300,
      status,
      headers: { get: () => null },
      json: async () => body,
    } as unknown as Response;
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function typeRationale(user: ReturnType<typeof userEvent.setup>) {
  // Single paste event instead of character-by-character typing: per-char
  // typing into a controlled MUI textarea proved flaky under load (a
  // timed-out test left a racing typing loop that interleaved characters).
  const input = screen.getByTestId("rationale-input");
  await user.clear(input);
  await user.paste(VALID_RATIONALE);
  return input;
}

describe("ReviewActionBar", () => {
  it("disables submit without a valid rationale (AC2)", async () => {
    const user = userEvent.setup();
    stubPost(201, {});
    renderBar();

    const confirm = screen.getByTestId("confirm-button");
    const reject = screen.getByTestId("reject-button");
    expect(confirm).toBeDisabled();
    expect(reject).toBeDisabled();

    // Too short (< 10 characters): still disabled.
    await user.type(screen.getByTestId("rationale-input"), "too short");
    expect(confirm).toBeDisabled();

    // Valid rationale: enabled.
    await user.clear(screen.getByTestId("rationale-input"));
    await user.paste(VALID_RATIONALE);
    expect(confirm).toBeEnabled();
    expect(reject).toBeEnabled();
  });

  it("POSTs with If-Match and Idempotency-Key headers (AC2, R1)", async () => {
    const user = userEvent.setup();
    const fetchMock = stubPost(201, {
      candidate: { review: { audit_cursor: "audit:0000000000008132" } },
      new_etag: '"2"',
      audit_event_id: "11111111-2222-4333-8444-555555555555",
    });
    renderBar();
    await typeRationale(user);

    await user.click(screen.getByTestId("confirm-button"));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/candidates/candidate_2/review-actions");
    expect(init.method).toBe("POST");
    const headers = init.headers as Record<string, string>;
    expect(headers["if-match"]).toBe('"1"');
    expect(headers["idempotency-key"]).toMatch(UUID_RE);
    expect(JSON.parse(String(init.body))).toEqual({
      action: "CONFIRM_UNIDENTIFIED",
      rationale: VALID_RATIONALE,
    });
  });

  it("shows the emerald success banner with the audit cursor on 201", async () => {
    const user = userEvent.setup();
    stubPost(201, {
      candidate: { review: { audit_cursor: "audit:0000000000008132" } },
      new_etag: '"2"',
      audit_event_id: "11111111-2222-4333-8444-555555555555",
    });
    renderBar();
    await typeRationale(user);
    await user.click(screen.getByTestId("confirm-button"));

    const banner = await screen.findByTestId("success-banner");
    expect(banner).toHaveTextContent("Action committed");
    expect(banner).toHaveTextContent("audit:0000000000008132");
  });

  it("shows the rose error banner with current state on 409 (Phase 1 section 7)", async () => {
    const user = userEvent.setup();
    stubPost(409, {
      code: "STALE_VERSION",
      detail: "If-Match \"1\" does not match current entity_version 2",
      current_state: "CONFIRMED_UNIDENTIFIED",
      current_version: 2,
      etag: '"2"',
    });
    renderBar();
    await typeRationale(user);
    await user.click(screen.getByTestId("confirm-button"));

    const banner = await screen.findByTestId("error-banner");
    expect(banner).toHaveTextContent("STALE_VERSION");
    expect(banner).toHaveTextContent(
      "Current state: CONFIRMED_UNIDENTIFIED",
    );
  });

  it("REJECT posts the REJECT action", async () => {
    const user = userEvent.setup();
    const fetchMock = stubPost(201, {
      candidate: { review: { audit_cursor: "audit:0000000000008131" } },
      new_etag: '"2"',
      audit_event_id: "99999999-8888-4777-8666-555555555555",
    });
    renderBar();
    await typeRationale(user);
    await user.click(screen.getByTestId("reject-button"));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(JSON.parse(String(init.body)).action).toBe("REJECT");
  });

  it("disables both actions for non-PENDING candidates with a note", async () => {
    stubPost(201, {});
    renderBar("AUTO_CLOSED_KNOWN");
    await screen.findByTestId("review-disabled-note");
    expect(screen.getByTestId("confirm-button")).toBeDisabled();
    expect(screen.getByTestId("reject-button")).toBeDisabled();
  });

  it("newIdempotencyKey produces UUID-shaped keys", () => {
    for (let i = 0; i < 20; i++) {
      expect(newIdempotencyKey()).toMatch(UUID_RE);
    }
  });
});
