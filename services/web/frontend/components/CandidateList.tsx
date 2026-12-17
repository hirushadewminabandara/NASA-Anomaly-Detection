"use client";

/**
 * Candidate list screen (Phase 1 spec section 7): filterable table of
 * candidates, clickable rows into the detail screen. Loading, error and
 * empty states are all visible - no silent failures.
 */

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  LinearProgress,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { listCandidates } from "../lib/api";

const STATUS_OPTIONS = [
  "",
  "PENDING_REVIEW",
  "AUTO_CLOSED_KNOWN",
  "ARTIFACT_CLOSED",
  "EVIDENCE_STALE",
  "CONFIRMED_UNIDENTIFIED",
  "REJECTED",
];

const STATUS_COLORS: Record<string, "default" | "warning" | "success" | "error" | "info"> = {
  PENDING_REVIEW: "warning",
  CONFIRMED_UNIDENTIFIED: "success",
  REJECTED: "error",
  AUTO_CLOSED_KNOWN: "default",
  ARTIFACT_CLOSED: "info",
  EVIDENCE_STALE: "info",
};

export default function CandidateList() {
  const router = useRouter();
  const [status, setStatus] = useState("");

  const query = useQuery({
    queryKey: ["candidates", { status }],
    queryFn: () =>
      listCandidates({ status: status === "" ? undefined : status, limit: 200 }),
  });

  if (query.isPending) {
    return (
      <Box data-testid="candidate-list-loading">
        {/* Loading indicators are redundant with the adjacent text, so they
            are hidden from AT (axe aria-progressbar-name; Tract 3). */}
        <LinearProgress data-testid="list-loading-bar" aria-hidden="true" />
        <Box display="flex" alignItems="center" gap={1} mt={2}>
          <CircularProgress size={18} aria-hidden="true" />
          <Typography variant="body2">Loading candidates...</Typography>
        </Box>
      </Box>
    );
  }

  if (query.isError) {
    return (
      <Alert severity="error" data-testid="candidate-list-error">
        Could not load candidates: {query.error.message}
      </Alert>
    );
  }

  const items = query.data.items;

  return (
    <Box>
      <Box
        display="flex"
        alignItems="center"
        gap={2}
        mb={2}
        flexWrap="wrap"
      >
        <Typography variant="h5">Candidates</Typography>
        <Box display="flex" alignItems="center" gap={1}>
          <Typography variant="body2" color="text.secondary">
            Status
          </Typography>
          <select
            id="status-filter"
            data-testid="status-filter"
            aria-label="Filter by status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            style={{
              background: "#111a2e",
              color: "#e2e8f0",
              border: "1px solid #334155",
              borderRadius: 6,
              padding: "6px 10px",
            }}
          >
            {STATUS_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option === "" ? "All statuses" : option}
              </option>
            ))}
          </select>
        </Box>
        <Typography variant="body2" color="text.secondary" data-testid="list-total">
          {items.length} of {query.data.total} candidates
        </Typography>
      </Box>

      {items.length === 0 ? (
        <Alert severity="info" data-testid="candidate-list-empty">
          No candidates match the current filter.
        </Alert>
      ) : (
        <Paper variant="outlined">
          <Table size="small" data-testid="candidate-table">
            <TableHead>
              <TableRow>
                <TableCell>Designation</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Priority</TableCell>
                <TableCell>Queue</TableCell>
                <TableCell>Position (deg)</TableCell>
                <TableCell>Created (UTC)</TableCell>
                <TableCell>Evidence</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {items.map((candidate) => (
                <TableRow
                  key={candidate.candidate_id}
                  hover
                  data-testid={"candidate-row-" + candidate.candidate_id}
                  onClick={() =>
                    router.push("/candidates/" + candidate.candidate_id)
                  }
                  sx={{ cursor: "pointer" }}
                >
                  <TableCell>{candidate.internal_designation}</TableCell>
                  <TableCell>
                    <Chip
                      label={candidate.status}
                      size="small"
                      color={STATUS_COLORS[candidate.status] ?? "default"}
                    />
                  </TableCell>
                  <TableCell>{candidate.scores.priority.toFixed(2)}</TableCell>
                  <TableCell>{candidate.queue_tier}</TableCell>
                  <TableCell>
                    {candidate.position.ra_icrs_deg.toFixed(4)},{" "}
                    {candidate.position.dec_icrs_deg.toFixed(4)}
                  </TableCell>
                  <TableCell>{candidate.created_at}</TableCell>
                  <TableCell>{candidate.evidence_state}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Paper>
      )}
    </Box>
  );
}
