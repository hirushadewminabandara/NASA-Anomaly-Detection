"use client";

/**
 * Light-curve chart (task R7): Recharts line chart of the mock light
 * curve served by the BFF detail endpoint. Animation is disabled so the
 * chart is stable under tests and E2E.
 */

import { Box } from "@mui/material";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LightCurvePoint } from "../lib/types";

export default function LightCurveChart({
  points,
}: {
  points: LightCurvePoint[];
}) {
  return (
    <Box data-testid="lightcurve-chart" height={260} width="100%">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={points} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
          <XAxis
            dataKey="time_mjd"
            tick={{ fontSize: 11, fill: "#94a3b8" }}
            stroke="#334155"
            domain={["dataMin", "dataMax"]}
          />
          <YAxis
            dataKey="flux_njy"
            tick={{ fontSize: 11, fill: "#94a3b8" }}
            stroke="#334155"
            width={52}
            label={{
              value: "flux (nJy)",
              angle: -90,
              position: "insideLeft",
              fill: "#94a3b8",
              fontSize: 11,
            }}
          />
          <Tooltip
            contentStyle={{
              background: "#111a2e",
              border: "1px solid #334155",
              borderRadius: 6,
            }}
          />
          <Line
            type="monotone"
            dataKey="flux_njy"
            stroke="#7dd3fc"
            dot={false}
            strokeWidth={1.5}
            isAnimationActive={false}
            name="flux"
          />
        </LineChart>
      </ResponsiveContainer>
    </Box>
  );
}
