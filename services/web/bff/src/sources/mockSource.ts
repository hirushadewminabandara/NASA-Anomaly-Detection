/**
 * The mock CandidateSource (task Approach A: "mockSource wraps the existing
 * mock store, unchanged behavior").
 *
 * MockStore (mock/store.ts) already exposes the full CandidateSource shape -
 * get / listAll / matches / lightcurves / crossmatchResults / idempotency /
 * applyReviewAction - so the mock source IS the store. Returning it typed as
 * CandidateSource changes nothing at runtime; the 52 existing bff tests keep
 * exercising the identical code path (task constraint: mock default stays).
 */
import { MockStore } from "../mock/store";
import type { CandidateSource } from "./types";

export function mockSource(store: MockStore): CandidateSource {
  // MockStore structurally satisfies CandidateSource; no adapter needed.
  return store;
}