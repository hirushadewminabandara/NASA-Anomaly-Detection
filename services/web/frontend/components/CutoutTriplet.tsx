"use client";

/**
 * Cutout triplet (task R6): the three BFF SVG endpoints rendered inline
 * via <img>. No PNG/JPEG assets exist (task AC7).
 */

import { Box, Typography } from "@mui/material";
import { BFF_URL } from "../lib/api";

const KINDS = ["science", "reference", "difference"] as const;

export interface CutoutUris {
  science: string;
  reference: string;
  difference: string;
}

export default function CutoutTriplet({ cutouts }: { cutouts: CutoutUris }) {
  return (
    <Box
      data-testid="cutout-triplet"
      display="flex"
      gap={2}
      flexWrap="wrap"
    >
      {KINDS.map((kind) => (
        <Box key={kind} textAlign="center">
          <img
            src={BFF_URL + cutouts[kind]}
            alt={kind + " cutout (simulated 64x64)"}
            data-testid={"cutout-" + kind}
            width={128}
            height={128}
            style={{
              border: "1px solid #1e293b",
              borderRadius: 4,
              imageRendering: "pixelated",
              background: "#0a0f1e",
            }}
          />
          <Typography variant="caption" display="block">
            {kind}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}
