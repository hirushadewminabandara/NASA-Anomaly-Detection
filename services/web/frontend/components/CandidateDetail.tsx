"use client";

/**
 * Candidate detail screen (task scope, Phase 1 spec section 7): cutouts,
 * light curve, catalog cross-match table, scores + priority_inputs,
 * provenance timeline and the review action bar. Every block renders
 * from the BFF detail response; the ETag from that response feeds the
 * review action's If-Match header.
 */

import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Grid,
  Paper,
  Typography,
} from "@mui/material";
import { getCandidate } from "../lib/api";
import CatalogMatchTable from "./CatalogMatchTable";
import CutoutTriplet from "./CutoutTriplet";
import LightCurveChart from "./LightCurveChart";
import ProvenanceTimeline from "./ProvenanceTimeline";
import ReviewActionBar from "./ReviewActionBar";
import ScoreExplanation from "./ScoreExplanation";

const STATUS_COLORS: Record<
  string,
  "default" | "warning" | "success" | "error" | "info"
> = {
  PENDING_REVIEW: "warning",
  CONFIRMED_UNIDENTIFIED: "success",
  REJECTED: "error",
  AUTO_CLOSED_KNOWN: "default",
  ARTIFACT_CLOSED: "info",
  EVIDENCE_STALE: "info",
};

export default function CandidateDetail({
  candidateId,
}: {
  candidateId: string;
}) {
  const query = useQuery({
    queryKey: ["candidate", candidateId],
    queryFn: () => getCandidate(candidateId),
  });

  if (query.isPending) {
    return (
      <Box
        data-testid="candidate-detail-loading"
        display="flex"
        alignItems="center"
        gap={1}
      >
        {/* Redundant with the adjacent text; hidden from AT (Tract 3). */}
        <CircularProgress size={18} aria-hidden="true" />
        <Typography variant="body2">Loading candidate...</Typography>
      </Box>
    );
  }

  if (query.isError) {
    return (
      <Alert severity="error" data-testid="candidate-detail-error">
        Could not load candidate: {query.error.message}
      </Alert>
    );
  }

  const { detail, etag } = query.data;
  const candidate = detail.candidate;

  return (
    <Box data-testid="candidate-detail">
      <Box display="flex" alignItems="center" gap={1.5} mb={2} flexWrap="wrap">
        <Typography variant="h5" data-testid="candidate-designation">
          {candidate.internal_designation}
        </Typography>
        <Chip
          label={candidate.status}
          color={STATUS_COLORS[candidate.status] ?? "default"}
          data-testid="candidate-status"
        />
        <Chip
          label={"evidence: " + candidate.evidence_state}
          variant="outlined"
          size="small"
        />
        <Chip
          label={"entity v" + candidate.review.entity_version}
          variant="outlined"
          size="small"
        />
        <Chip
          label={candidate.extension.queue_tier + " queue"}
          color="primary"
          variant="outlined"
          size="small"
        />
      </Box>

      {candidate.evidence_state === "EVIDENCE_STALE" && (
        <Alert severity="warning" sx={{ mb: 2 }} data-testid="stale-banner">
          Evidence is stale: {candidate.evidence_stale_reason ??
            "retry cap reached"}. Confirmation is disabled until
          re-enrichment completes.
        </Alert>
      )}

      <Grid container spacing={2}>
        <Grid item xs={12} md={5}>
          <Paper variant="outlined" sx={{ p: 2 }}>
            <Typography variant="subtitle2" gutterBottom>
              Cutouts (simulated 64x64)
            </Typography>
            <CutoutTriplet cutouts={detail.cutouts} />
          </Paper>
        </Grid>
        <Grid item xs={12} md={7}>
          <Paper variant="outlined" sx={{ p: 2 }}>
            <Typography variant="subtitle2" gutterBottom>
              Light curve
            </Typography>
            <LightCurveChart points={detail.lightcurve} />
          </Paper>
        </Grid>
        <Grid item xs={12}>
          <CatalogMatchTable matches={detail.matches} />
        </Grid>
        <Grid item xs={12} md={6}>
          <ScoreExplanation
            scores={candidate.scores}
            priorityInputs={candidate.extension.priority_inputs}
            queueTier={candidate.extension.queue_tier}
            semanticsVersion={candidate.scores.score_semantics_version}
          />
        </Grid>
        <Grid item xs={12} md={6}>
          <ProvenanceTimeline
            provenance={candidate.provenance}
            configHash={candidate.extension.config_hash}
            evidenceHash={candidate.evidence.evidence_hash}
            auditCursor={candidate.review.audit_cursor}
          />
        </Grid>
        <Grid item xs={12}>
          <ReviewActionBar
            candidateId={candidate.candidate_id}
            status={candidate.status}
            etag={etag}
          />
        </Grid>
      </Grid>
    </Box>
  );
}
