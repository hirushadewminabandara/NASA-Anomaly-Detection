/**
 * BFF fetch wrappers (task R10, R14). The BFF URL comes from the
 * NEXT_PUBLIC_BFF_URL env var (default: the BFF dev default). All calls
 * go to the BFF only - no direct service calls (Phase 1 spec section 5).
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
  const res = await fetch(url);
  if (!res.ok) throw new ApiError(res.status, await readProblem(res));
  return (await res.json()) as CandidateListResponse;
}

export interface CandidateFetch {
  detail: CandidateDetailResponse;
  etag: string;
}

export async function getCandidate(id: string): Promise<CandidateFetch> {
  const res = await fetch(BFF_URL + "/api/v1/candidates/" + id);
  if (!res.ok) throw new ApiError(res.status, await readProblem(res));
  return {
    detail: (await res.json()) as CandidateDetailResponse,
    etag: res.headers.get("etag") ?? "",
  };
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
 * POST a review action with the required headers (task R1, R2):
 * If-Match (quoted ETag) + Idempotency-Key (UUID). Does NOT throw on
 * 4xx - the caller renders the problem body (a 409 must surface the
 * current evidence/state for re-review, Phase 1 spec section 7).
 */
export async function submitReviewAction(
  id: string,
  body: ReviewSubmit,
  etag: string,
  idempotencyKey: string,
): Promise<ReviewSubmitResult> {
  const url = BFF_URL + "/api/v1/candidates/" + id + "/review-actions";
  const res = await fetch(url, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "if-match": etag,
      "idempotency-key": idempotencyKey,
    },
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
