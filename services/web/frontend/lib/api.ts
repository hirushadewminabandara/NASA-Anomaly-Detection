/**
 * BFF fetch wrappers (task R10, R14 + Phase 2 Option C).
 *
 * The BFF URL comes from the NEXT_PUBLIC_BFF_URL env var (default: the BFF
 * dev default). All calls go to the BFF only - no direct service calls
 * (Phase 1 spec section 5). Phase 2 Option C: every request carries
 * credentials (the HttpOnly session cookie), review-action POSTs carry the
 * per-session X-CSRF-Token, and the session endpoint drives the
 * login/logout UI (PHASE2_OIDC_SCOPE.md D3/D5).
 */

import type {
  CandidateDetailResponse,
  CandidateListResponse,
  ProblemDetails,
} from "./types";

export const BFF_URL =
  process.env.NEXT_PUBLIC_BFF_URL ?? "http://localhost:4000";

export class ApiError extends Error {
  readonly status: number;
  readonly problem: ProblemDetails | null;

  constructor(status: number, problem: ProblemDetails | null) {
    super(problem?.detail ?? `request failed with status ${status}`);
    this.status = status;
    this.problem = problem;
  }
}

export interface ListParams {
  status?: string;
  limit?: number;
  after?: string;
  sort?: string;
}

export async function listCandidates(
  params: ListParams = {},
): Promise<CandidateListResponse> {
  const qs = new URLSearchParams();
  if (params.status) qs.set("status", params.status);
  if (params.limit) qs.set("limit", String(params.limit));
  if (params.after) qs.set("after", params.after);
  if (params.sort) qs.set("sort", params.sort);
  const query = qs.toString();
  const url = BFF_URL + "/api/v1/candidates" + (query ? "?" + query : "");
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok) throw new ApiError(res.status, await readProblem(res));
  return (await res.json()) as CandidateListResponse;
}

export interface CandidateFetch {
  detail: CandidateDetailResponse;
  etag: string;
}

export async function getCandidate(id: string): Promise<CandidateFetch> {
  const res = await fetch(BFF_URL + "/api/v1/candidates/" + id, {
    credentials: "include",
  });
  if (!res.ok) throw new ApiError(res.status, await readProblem(res));
  return {
    detail: (await res.json()) as CandidateDetailResponse,
    etag: res.headers.get("etag") ?? "",
  };
}

// ---- Session (Phase 2 Option C, D3/D5) ---------------------------------

export interface SessionInfo {
  subject: string;
  email?: string;
  name?: string;
  roles: string[];
  csrf_token: string;
  expires_at: string;
}

/** Roles allowed to POST review actions (parent 5.2/11.1). */
export const REVIEW_ROLES = ["reviewer", "pi_admin"] as const;

/** True when the role list includes a review-capable role (fail closed). */
export function hasReviewRole(roles: string[] | undefined): boolean {
  return !!roles?.some((r) => (REVIEW_ROLES as readonly string[]).includes(r));
}

/**
 * Current session, or null when unauthenticated (401). Never throws on 401
 * - the UI renders the logged-out state; other errors throw ApiError.
 */
export async function fetchSession(): Promise<SessionInfo | null> {
  const res = await fetch(BFF_URL + "/api/v1/auth/session", {
    credentials: "include",
  });
  if (res.status === 401) return null;
  if (!res.ok) throw new ApiError(res.status, await readProblem(res));
  return (await res.json()) as SessionInfo;
}

/**
 * Sign out: the BFF destroys the server session + clears the cookie. The
 * CSRF token comes from the current session (logout is state-changing).
 */
export async function logout(): Promise<void> {
  const session = await fetchSession();
  if (!session) return;
  await fetch(BFF_URL + "/api/v1/auth/logout", {
    method: "POST",
    credentials: "include",
    headers: { "x-csrf-token": session.csrf_token },
  });
}

/** Where the browser starts the OIDC login redirect (BFF -> IdP). */
export function loginUrl(): string {
  return BFF_URL + "/api/v1/auth/login";
}

export type ReviewAction = "CONFIRM_UNIDENTIFIED" | "REJECT";

export interface ReviewSubmit {
  action: ReviewAction;
  rationale: string;
}

export interface ReviewSubmitResult {
  status: number;
  result: unknown;
}

/**
 * POST a review action with the required headers (task R1, R2 + Option C):
 * If-Match (quoted ETag) + Idempotency-Key (UUID) + X-CSRF-Token (session,
 * when provided) + credentials (the session cookie). Does NOT throw on 4xx
 * - the caller renders the problem body (a 409 must surface the current
 * evidence/state for re-review, Phase 1 spec section 7; 401/403 surface the
 * auth state).
 */
export async function submitReviewAction(
  id: string,
  body: ReviewSubmit,
  etag: string,
  idempotencyKey: string,
  csrfToken?: string,
): Promise<ReviewSubmitResult> {
  const url = BFF_URL + "/api/v1/candidates/" + id + "/review-actions";
  const headers: Record<string, string> = {
    "content-type": "application/json",
    "if-match": etag,
    "idempotency-key": idempotencyKey,
  };
  if (csrfToken) headers["x-csrf-token"] = csrfToken;
  const res = await fetch(url, {
    method: "POST",
    credentials: "include",
    headers,
    body: JSON.stringify(body),
  });
  let result: unknown = null;
  try {
    result = await res.json();
  } catch {
    result = null;
  }
  return { status: res.status, result };
}

async function readProblem(res: Response): Promise<ProblemDetails | null> {
  try {
    return (await res.json()) as ProblemDetails;
  } catch {
    return null;
  }
}