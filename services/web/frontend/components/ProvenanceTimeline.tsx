"use client";

/**
 * Provenance timeline (task R4, Phase 1 spec section 7): run_id, code
 * commit, container digest, model versions, policy version, config hash,
 * evidence hash and the audit cursor - each row labelled and copyable.
 */

import { Box, Paper, Typography } from "@mui/material";
import type { Provenance } from "../lib/types";

function Entry({
  testId,
  label,
  value,
}: {
  testId: string;
  label: string;
  value: string;
}) {
  return (
    <Box
      data-testid={testId}
      display="flex"
      gap={1}
      alignItems="baseline"
      py={0.5}
      sx={{ borderBottom: "1px solid #1e293b" }}
    >
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ width: 150, flexShrink: 0 }}
      >
        {label}
      </Typography>
      <Typography
        variant="body2"
        fontFamily="monospace"
        sx={{ wordBreak: "break-all" }}
      >
        {value}
      </Typography>
    </Box>
  );
}

export default function ProvenanceTimeline({
  provenance,
  configHash,
  evidenceHash,
  auditCursor,
}: {
  provenance: Provenance;
  configHash: string;
  evidenceHash: string;
  auditCursor: string;
}) {
  const models = provenance.model_versions;
  return (
    <Paper data-testid="provenance-timeline" variant="outlined" sx={{ p: 2 }}>
      <Typography variant="subtitle2" mb={1}>
        Provenance
      </Typography>
      <Entry testId="provenance-run_id" label="run_id" value={provenance.run_id} />
      <Entry
        testId="provenance-code_commit"
        label="code_commit"
        value={provenance.code_commit}
      />
      <Entry
        testId="provenance-container_digest"
        label="container_digest"
        value={provenance.container_digest}
      />
      <Entry
        testId="provenance-model_real_bogus"
        label="model real_bogus"
        value={models.real_bogus}
      />
      <Entry
        testId="provenance-model_anomaly"
        label="model anomaly"
        value={models.anomaly}
      />
      <Entry
        testId="provenance-model_classifier"
        label="model classifier"
        value={models.classifier}
      />
      <Entry
        testId="provenance-policy_version"
        label="policy_version"
        value={provenance.policy_version}
      />
      <Entry testId="provenance-config_hash" label="config_hash" value={configHash} />
      <Entry
        testId="provenance-evidence_hash"
        label="evidence_hash"
        value={evidenceHash}
      />
      <Entry
        testId="provenance-audit_cursor"
        label="audit_cursor"
        value={auditCursor}
      />
    </Paper>
  );
}
