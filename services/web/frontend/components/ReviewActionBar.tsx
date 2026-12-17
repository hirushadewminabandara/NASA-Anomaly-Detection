"use client";

/**
 * Review action bar (task R1-R5, Phase 1 spec section 7 + Phase 2 Option C).
 *
 * - Confirm / reject buttons with a shared rationale field
 *   (10-10,000 characters, parent section 5.3).
 * - POST carries If-Match (the candidate ETag) + a fresh
 *   Idempotency-Key (UUID) per attempt + the per-session X-CSRF-Token
 *   (Option C D3). The key is reused only for retries of the same attempt
 *   and regenerated after a commit.
 * - Role guard (parent 5.2/11.1): only reviewer / pi_admin may POST; any
 *   other role sees a visible note (fail closed, never silently allowed).
 * - Session aware (Option C): an unauthenticated session (401) shows a
 *   login prompt; a 401/403 on submit surfaces a visible banner (no silent
 *   failures).
 * - Success: emerald banner with the new audit cursor; the detail and
 *   list queries are invalidated so both refetch (no SSE in Phase 1).
 * - 409 (stale ETag / invalid transition / idempotency conflict): rose
 *   banner carrying the BFF's current state + evidence for re-review.
 * - Non-PENDING candidates: buttons disabled with an explanatory note;
 *   EVIDENCE_STALE disables confirmation with an amber explanation.
 * - Submit is disabled without a valid rationale (no silent failures:
 *   every outcome renders a visible banner).
 */

import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Paper,
  TextField,
  Typography,
} from "@mui/material";
import {
  fetchSession,
  hasReviewRole,
  loginUrl,
  submitReviewAction,
  type ReviewAction,
} from "../lib/api";
import type { ProblemDetails } from "../lib/types";

const RATIONALE_MIN = 10;
const RATIONALE_MAX = 10000;

/** UUID v4 for the Idempotency-Key header, with a fallback for
 *  environments lacking crypto.randomUUID (older jsdom). */
export function newIdempotencyKey(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

interface CommittedShape {
  candidate?: { review?: { audit_cursor?: string } };
}

export default function ReviewActionBar({
  candidateId,
  status,
  etag,
}: {
  candidateId: string;
  status: string;
  etag: string;
}) {
  const [rationale, setRationale] = useState("");
  const keyRef = useRef<string>(newIdempotencyKey());
  const queryClient = useQueryClient();

  // Session (Option C): drives the role guard + the CSRF token.
  const sessionQuery = useQuery({ queryKey: ["session"], queryFn: fetchSession });
  const session = sessionQuery.data; // SessionInfo | null | undefined
  const sessionLoading = sessionQuery.isPending;
  const loggedIn = !!session;
  const mayReview = hasReviewRole(session?.roles);

  const mutation = useMutation({
    mutationFn: async (action: ReviewAction) =>
      submitReviewAction(
        candidateId,
        { action, rationale: rationale.trim() },
        etag,
        keyRef.current,
        session?.csrf_token,
      ),
    onSuccess: (result) => {
      if (result.status === 201) {
        // A committed action consumes the key; the next attempt gets a
        // fresh one (task R3: different key -> new action).
        keyRef.current = newIdempotencyKey();
      }
      void queryClient.invalidateQueries({ queryKey: ["candidate", candidateId] });
      void queryClient.invalidateQueries({ queryKey: ["candidates"] });
    },
  });

  const trimmed = rationale.trim();
  const rationaleValid =
    trimmed.length >= RATIONALE_MIN && trimmed.length <= RATIONALE_MAX;
  const canReview = status === "PENDING_REVIEW";
  const disabled =
    !canReview || !mayReview || !rationaleValid || mutation.isPending || sessionLoading;

  const result = mutation.data;
  const committed = result !== undefined && result.status === 201;
  const submitStatus = result?.status;
  const problem =
    result !== undefined && result.status !== 201
      ? (result.result as ProblemDetails | null)
      : null;
  const auditCursor = committed
    ? (result.result as CommittedShape)?.candidate?.review?.audit_cursor
    : undefined;

  return (
    <Paper data-testid="review-action-bar" variant="outlined" sx={{ p: 2 }}>
      <Typography variant="subtitle2" mb={1}>
        Review action
      </Typography>

      {!sessionLoading && !loggedIn && (
        <Alert severity="info" sx={{ mb: 1.5 }} data-testid="review-login-note">
          Sign in to review candidates.{" "}
          <Box component="a" href={loginUrl()} color="primary">
            Log in
          </Box>
        </Alert>
      )}

      {loggedIn && !mayReview && (
        <Alert severity="warning" sx={{ mb: 1.5 }} data-testid="review-role-note">
          Your role ({session?.roles?.join(", ") || "none"}) cannot review
          candidates; a reviewer or PI role is required (parent section 5.2).
        </Alert>
      )}

      {!canReview && (
        <Alert
          severity={status === "EVIDENCE_STALE" ? "warning" : "info"}
          sx={{ mb: 1.5 }}
          data-testid="review-disabled-note"
        >
          {status === "EVIDENCE_STALE"
            ? "Evidence is stale: confirmation is disabled until re-enrichment completes (Phase 1 spec section 7)."
            : `This candidate is ${status}; only PENDING_REVIEW accepts review actions.`}
        </Alert>
      )}

      <TextField
        label="Rationale"
        multiline
        minRows={3}
        fullWidth
        value={rationale}
        onChange={(event) => setRationale(event.target.value)}
        inputProps={{
          "data-testid": "rationale-input",
          "aria-label": "Rationale",
        }}
        helperText={`${trimmed.length} / ${RATIONALE_MAX} characters (minimum ${RATIONALE_MIN} required)`}
        sx={{ mb: 1.5 }}
      />

      <Box display="flex" gap={2} flexWrap="wrap">
        <Button
          variant="contained"
          color="success"
          disabled={disabled}
          data-testid="confirm-button"
          onClick={() => mutation.mutate("CONFIRM_UNIDENTIFIED")}
          startIcon={
            mutation.isPending ? (
              // Decorative startIcon: the button text is the accessible name
              // (axe aria-progressbar-name; Tract 3).
              <CircularProgress size={16} color="inherit" aria-hidden="true" />
            ) : undefined
          }
        >
          CONFIRM_UNIDENTIFIED
        </Button>
        <Button
          variant="outlined"
          color="error"
          disabled={disabled}
          data-testid="reject-button"
          onClick={() => mutation.mutate("REJECT")}
        >
          REJECT
        </Button>
      </Box>

      {committed && (
        <Alert severity="success" sx={{ mt: 2 }} data-testid="success-banner">
          Action committed
          {auditCursor ? ` - audit cursor ${auditCursor}` : ""}. The list and
          detail have been refreshed.
        </Alert>
      )}

      {!committed && submitStatus === 401 && (
        <Alert severity="error" sx={{ mt: 2 }} data-testid="error-banner">
          Session expired or unauthenticated - log in again to review.
        </Alert>
      )}

      {!committed && submitStatus !== 401 && problem && (
        <Alert severity="error" sx={{ mt: 2 }} data-testid="error-banner">
          {problem.code}: {problem.detail}
          {typeof problem.current_state === "string"
            ? ` Current state: ${problem.current_state}; re-review with the current ETag.`
            : ""}
        </Alert>
      )}

      {mutation.isError && (
        <Alert severity="error" sx={{ mt: 2 }} data-testid="error-banner">
          Request failed: {mutation.error.message}
        </Alert>
      )}
    </Paper>
  );
}