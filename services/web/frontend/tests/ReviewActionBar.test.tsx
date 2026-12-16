/**
 * ReviewActionBar component tests (task AC2 + Phase 2 Option C): submit
 * disabled without a valid rationale; POST carries If-Match +
 * Idempotency-Key + X-CSRF-Token; 201 shows the emerald success banner
 * with the audit cursor; 409 shows the rose error banner with the current
 * state; the role guard disables review for non-reviewer roles; a 401
 * session shows the login prompt. fetch is stubbed - no network.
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
const TEST_CSRF = "test-csrf-token-0123456789abcdef";

const REVIEWER_SESSION = {
  subject: "test-user",
  name: "Test Reviewer",
  roles: ["reviewer"],
  csrf_token: TEST_CSRF,
  expires_at: "2027-01-01T00:00:00.000Z",
};

interface StubOpts {
  /** object = session payload; null = 401 (logged out). */
  session?: unknown;
  postStatus?: number;
  postBody?: unknown;
}

function jsonResponse(
  status: number,
  body: unknown,
): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => null },
    json: async () => body,
  } as unknown as Response;
}

function stubFetch(opts: StubOpts = {}) {
  const session = opts.session === undefined ? REVIEWER_SESSION : opts.session;
  const postStatus = opts.postStatus ?? 201;
  const postBody = opts.postBody ?? {};
  const fetchMock = vi.fn(async (input: unknown) => {
    const url = String(input);
    if (url.includes("/api/v1/auth/session")) {
      if (session === null) {
        return jsonResponse(401, { code: "UNAUTHENTICATED" });
      }
      return jsonResponse(200, session);
    }
    return jsonResponse(postStatus, postBody);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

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

async function typeRationale(user: ReturnType<typeof userEvent.setup>) {
  // Single paste event instead of character-by-character typing: per-char
  // typing into a controlled MUI textarea proved flaky under load.
  const input = screen.getByTestId("rationale-input");
  await user.clear(input);
  await user.paste(VALID_RATIONALE);
  return input;
}

/** Paste a valid rationale and wait for the session query to settle so the
 *  role guard enables the buttons (Option C: the CSRF/role come from the
 *  async session fetch). */
async function typeValidRationaleAndAwaitEnabled(
  user: ReturnType<typeof userEvent.setup>,
) {
  await typeRationale(user);
  await waitFor(() =>
    expect(screen.getByTestId("confirm-button")).toBeEnabled(),
  );
}

function reviewActionCalls(fetchMock: ReturnType<typeof stubFetch>) {
  return fetchMock.mock.calls.filter((call) =>
    String(call[0]).includes("review-actions"),
  );
}

describe("ReviewActionBar", () => {
  it("disables submit without a valid rationale (AC2)", async () => {
    const user = userEvent.setup();
    stubFetch();
    renderBar();

    const confirm = screen.getByTestId("confirm-button");
    const reject = screen.getByTestId("reject-button");
    expect(confirm).toBeDisabled();
    expect(reject).toBeDisabled();

    // Too short (< 10 characters): still disabled.
    await user.type(screen.getByTestId("rationale-input"), "too short");
    expect(confirm).toBeDisabled();

    // Valid rationale (+ session loaded): enabled.
    await user.clear(screen.getByTestId("rationale-input"));
    await user.paste(VALID_RATIONALE);
    await waitFor(() => expect(confirm).toBeEnabled());
    await waitFor(() => expect(reject).toBeEnabled());
  });

  it("POSTs with If-Match, Idempotency-Key and X-CSRF-Token (AC2, R1, Option C D3)", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({
      postStatus: 201,
      postBody: {
        candidate: { review: { audit_cursor: "audit:0000000000008132" } },
        new_etag: '"2"',
        audit_event_id: "11111111-2222-4333-8444-555555555555",
      },
    });
    renderBar();
    await typeValidRationaleAndAwaitEnabled(user);

    await user.click(screen.getByTestId("confirm-button"));

    await waitFor(() => expect(reviewActionCalls(fetchMock)).toHaveLength(1));
    const [url, init] = reviewActionCalls(fetchMock)[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/candidates/candidate_2/review-actions");
    expect(init.method).toBe("POST");
    const headers = init.headers as Record<string, string>;
    expect(headers["if-match"]).toBe('"1"');
    expect(headers["idempotency-key"]).toMatch(UUID_RE);
    expect(headers["x-csrf-token"]).toBe(TEST_CSRF);
    expect(JSON.parse(String(init.body))).toEqual({
      action: "CONFIRM_UNIDENTIFIED",
      rationale: VALID_RATIONALE,
    });
  });

  it("shows the emerald success banner with the audit cursor on 201", async () => {
    const user = userEvent.setup();
    stubFetch({
      postStatus: 201,
      postBody: {
        candidate: { review: { audit_cursor: "audit:0000000000008132" } },
        new_etag: '"2"',
        audit_event_id: "11111111-2222-4333-8444-555555555555",
      },
    });
    renderBar();
    await typeValidRationaleAndAwaitEnabled(user);
    await user.click(screen.getByTestId("confirm-button"));

    const banner = await screen.findByTestId("success-banner");
    expect(banner).toHaveTextContent("Action committed");
    expect(banner).toHaveTextContent("audit:0000000000008132");
  });

  it("shows the rose error banner with current state on 409 (Phase 1 section 7)", async () => {
    const user = userEvent.setup();
    stubFetch({
      postStatus: 409,
      postBody: {
        code: "STALE_VERSION",
        detail: 'If-Match "1" does not match current entity_version 2',
        current_state: "CONFIRMED_UNIDENTIFIED",
        current_version: 2,
        etag: '"2"',
      },
    });
    renderBar();
    await typeValidRationaleAndAwaitEnabled(user);
    await user.click(screen.getByTestId("confirm-button"));

    const banner = await screen.findByTestId("error-banner");
    expect(banner).toHaveTextContent("STALE_VERSION");
    expect(banner).toHaveTextContent(
      "Current state: CONFIRMED_UNIDENTIFIED",
    );
  });

  it("REJECT posts the REJECT action", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({
      postStatus: 201,
      postBody: {
        candidate: { review: { audit_cursor: "audit:0000000000008131" } },
        new_etag: '"2"',
        audit_event_id: "99999999-8888-4777-8666-555555555555",
      },
    });
    renderBar();
    await typeValidRationaleAndAwaitEnabled(user);
    await user.click(screen.getByTestId("reject-button"));

    await waitFor(() => expect(reviewActionCalls(fetchMock)).toHaveLength(1));
    const [, init] = reviewActionCalls(fetchMock)[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(JSON.parse(String(init.body)).action).toBe("REJECT");
  });

  it("disables both actions for non-PENDING candidates with a note", async () => {
    stubFetch();
    renderBar("AUTO_CLOSED_KNOWN");
    await screen.findByTestId("review-disabled-note");
    expect(screen.getByTestId("confirm-button")).toBeDisabled();
    expect(screen.getByTestId("reject-button")).toBeDisabled();
  });

  it("disables review + shows a role note for a read_only session (Option C D4)", async () => {
    const user = userEvent.setup();
    stubFetch({
      session: {
        subject: "reader",
        roles: ["read_only"],
        csrf_token: TEST_CSRF,
        expires_at: "2027-01-01T00:00:00.000Z",
      },
    });
    renderBar();
    await screen.findByTestId("review-role-note");
    expect(screen.getByTestId("confirm-button")).toBeDisabled();
    expect(screen.getByTestId("reject-button")).toBeDisabled();
    // A valid rationale does not unlock a non-reviewer role (fail closed).
    await typeRationale(user);
    expect(screen.getByTestId("confirm-button")).toBeDisabled();
  });

  it("shows the login prompt + disables review when unauthenticated (401 session)", async () => {
    stubFetch({ session: null });
    renderBar();
    await screen.findByTestId("review-login-note");
    expect(screen.getByTestId("confirm-button")).toBeDisabled();
    expect(screen.getByTestId("reject-button")).toBeDisabled();
  });

  it("newIdempotencyKey produces UUID-shaped keys", () => {
    for (let i = 0; i < 20; i++) {
      expect(newIdempotencyKey()).toMatch(UUID_RE);
    }
  });
});