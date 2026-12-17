"use client";

/**
 * Scores panel (task R4, Phase 1 spec section 7): real_probability,
 * anomaly_score, ood_score, priority, queue_tier and the priority_inputs
 * breakdown (C/R/U/F/E). Per parent section 6.1, anomaly_score is
 * ranking-only - the panel says so explicitly.
 */

import {
  Box,
  Chip,
  LinearProgress,
  Paper,
  Typography,
} from "@mui/material";
import type { PriorityInputs, Scores } from "../lib/types";

const PRIORITY_INPUT_LABELS: Array<[keyof PriorityInputs, string]> = [
  ["class_utility", "C - class utility"],
  ["rarity", "R - rarity"],
  ["urgency", "U - urgency"],
  ["feasibility", "F - feasibility"],
  ["evidence_quality", "E - evidence quality"],
];

function ScoreRow({
  testId,
  label,
  value,
  color,
}: {
  testId: string;
  label: string;
  value: number;
  color: "success" | "primary" | "warning" | "info";
}) {
  return (
    <Box mb={1.5} data-testid={testId}>
      <Box display="flex" justifyContent="space-between">
        <Typography variant="body2">{label}</Typography>
        <Typography variant="body2" fontFamily="monospace">
          {value.toFixed(3)}
        </Typography>
      </Box>
      {/* Redundant visual - the adjacent label + numeric value carry the
          meaning as text (never color-only), so the bar is hidden from AT
          (clears axe aria-progressbar-name; Tract 3). */}
      <LinearProgress
        variant="determinate"
        value={Math.round(value * 100)}
        color={color}
        sx={{ height: 6, borderRadius: 3 }}
        aria-hidden="true"
      />
    </Box>
  );
}

export default function ScoreExplanation({
  scores,
  priorityInputs,
  queueTier,
  semanticsVersion,
}: {
  scores: Scores;
  priorityInputs: PriorityInputs;
  queueTier: string;
  semanticsVersion: string;
}) {
  return (
    <Paper data-testid="score-explanation" variant="outlined" sx={{ p: 2 }}>
      <Box display="flex" alignItems="center" gap={1} mb={1.5}>
        <Typography variant="subtitle2">Scores</Typography>
        <Chip
          label={queueTier + " queue"}
          color="primary"
          size="small"
          data-testid="queue-tier-chip"
        />
      </Box>

      <ScoreRow
        testId="score-real_probability"
        label="real_probability (calibrated)"
        value={scores.real_probability}
        color="success"
      />
      <ScoreRow
        testId="score-anomaly_score"
        label="anomaly_score (ranking-only)"
        value={scores.anomaly_score}
        color="primary"
      />
      <ScoreRow
        testId="score-ood_score"
        label="ood_score"
        value={scores.ood_score}
        color="warning"
      />
      <ScoreRow
        testId="score-priority"
        label="priority"
        value={scores.priority}
        color="info"
      />

      <Typography variant="subtitle2" mt={2} mb={1} data-testid="priority-inputs">
        priority_inputs breakdown
      </Typography>
      {PRIORITY_INPUT_LABELS.map(([key, label]) => (
        <Box
          key={key}
          display="flex"
          alignItems="center"
          gap={1}
          mb={0.5}
          data-testid={"priority-input-" + key}
        >
          <Typography variant="caption" sx={{ width: 170 }}>
            {label}
          </Typography>
          {/* Redundant visual - label + value carry the meaning as text;
              bar hidden from AT (axe aria-progressbar-name; Tract 3). */}
          <LinearProgress
            variant="determinate"
            value={Math.round(priorityInputs[key] * 100)}
            sx={{ height: 5, borderRadius: 3, flex: 1 }}
            aria-hidden="true"
          />
          <Typography variant="caption" fontFamily="monospace" sx={{ width: 40 }}>
            {priorityInputs[key].toFixed(2)}
          </Typography>
        </Box>
      ))}

      <Typography variant="caption" display="block" mt={1.5} color="text.secondary">
        Semantics: {semanticsVersion}. anomaly_score ranks candidates only;
        real_probability is the sole calibrated probability (parent 6.1).
      </Typography>
    </Paper>
  );
}
