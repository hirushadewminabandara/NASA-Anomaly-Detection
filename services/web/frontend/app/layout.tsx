import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { AppProviders } from "./providers";
import AuthBar from "../components/AuthBar";

export const metadata: Metadata = {
  title: "ASTRA Candidate Review",
  description:
    "Phase 1 web UI scaffold: candidate list + review detail (mock-data-driven)",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AppProviders>
          <header
            style={{
              borderBottom: "1px solid #1e293b",
              padding: "12px 24px",
              display: "flex",
              alignItems: "center",
              gap: 24,
            }}
          >
            <Link
              href="/candidates"
              style={{
                fontWeight: 700,
                color: "#e2e8f0",
                textDecoration: "none",
                letterSpacing: 0.3,
              }}
            >
              ASTRA Candidate Review
            </Link>
            <nav style={{ display: "flex", gap: 16 }} aria-label="Primary">
              <Link
                href="/candidates"
                style={{ color: "#94a3b8", textDecoration: "none" }}
              >
                Candidates
              </Link>
            </nav>
            <div style={{ marginLeft: "auto" }}>
              <AuthBar />
            </div>
          </header>
          <main style={{ padding: 24, maxWidth: 1200, margin: "0 auto" }}>
            {children}
          </main>
        </AppProviders>
      </body>
    </html>
  );
}
