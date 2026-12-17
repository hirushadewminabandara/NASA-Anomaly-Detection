"use client";

/**
 * Client-side providers: MUI dark "observing" theme (parent section
 * 11.5) + TanStack Query client (task R10).
 *
 * Feedback colors follow the standing rule: emerald = success,
 * amber = info, rose = error, indigo = loading/primary, orange = warning.
 */

import { useState, type ReactNode } from "react";
import { ThemeProvider, createTheme, CssBaseline } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const theme = createTheme({
  palette: {
    mode: "dark",
    background: { default: "#0b1220", paper: "#111a2e" },
    // indigo: loading / primary actions. Lightened #6366f1 -> #818cf8
    // (indigo-400) so primary-colored text/borders clear WCAG AA 4.5:1 on
    // the dark paper background (Tract 3; same hue family, semantics intact).
    primary: { main: "#818cf8" },
    success: { main: "#10b981" }, // emerald: committed actions
    info: { main: "#f59e0b" }, // amber: stale-evidence notices
    error: { main: "#f43f5e" }, // rose: API errors, 409s
    warning: { main: "#f97316" }, // orange: caution states
    text: { primary: "#e2e8f0", secondary: "#94a3b8" },
  },
  typography: {
    fontFamily: "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif",
  },
  components: {
    MuiTableContainer: { styleOverrides: { root: { borderRadius: 8 } } },
  },
});

export function AppProviders({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: 1, refetchOnWindowFocus: false },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        {children}
      </ThemeProvider>
    </QueryClientProvider>
  );
}
