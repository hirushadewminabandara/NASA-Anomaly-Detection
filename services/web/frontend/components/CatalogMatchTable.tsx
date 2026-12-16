"use client";

/**
 * Catalog cross-match table (task R8): one row per queried catalog,
 * using the services/crossmatch vocabulary (status, hypothesis,
 * identity_tier, posterior).
 */

import {
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import type { CatalogMatchRow } from "../lib/types";

export default function CatalogMatchTable({
  matches,
}: {
  matches: CatalogMatchRow[];
}) {
  return (
    <Paper data-testid="catalog-match-table" variant="outlined">
      <Typography variant="subtitle2" sx={{ p: 1.5, pb: 0.5 }}>
        Catalog cross-matches
      </Typography>
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell>Catalog</TableCell>
            <TableCell>Release</TableCell>
            <TableCell>Status</TableCell>
            <TableCell>Object ID</TableCell>
            <TableCell>Sep (&apos;)</TableCell>
            <TableCell>Hypothesis</TableCell>
            <TableCell>Tier</TableCell>
            <TableCell>Posterior</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {matches.map((m) => (
            <TableRow key={m.catalog} data-testid={"match-row-" + m.catalog}>
              <TableCell>{m.catalog}</TableCell>
              <TableCell>{m.release}</TableCell>
              <TableCell>{m.status}</TableCell>
              <TableCell>{m.catalog_object_id ?? "-"}</TableCell>
              <TableCell>
                {m.separation_arcsec === null ? "-" : m.separation_arcsec}
              </TableCell>
              <TableCell>{m.hypothesis ?? "-"}</TableCell>
              <TableCell>{m.identity_tier}</TableCell>
              <TableCell>{m.posterior.toFixed(3)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Paper>
  );
}
