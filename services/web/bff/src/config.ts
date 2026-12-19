/**
 * BFF configuration (task R14 + Phase 2 Option C).
 *
 * Every knob is an environment variable; nothing security-relevant is
 * hardcoded. AUTH_MODE defaults to "oidc"; "dev" is explicit and is
 * REFUSED when NODE_ENV=production (PHASE2_OIDC_SCOPE.md D1/D6). In oidc
 * mode a missing issuer/client id is a startup error (fail fast, E2).
 */

import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

export type AuthMode = "oidc" | "dev";
export type CandidateSourceMode = "mock" | "file";
export type AppRole = "operator" | "reviewer" | "pi_admin" | "read_only";

/** App roles (§11.1 mapped; the parent's `reader` maps to read_only). */
export const APP_ROLES: readonly AppRole[] = [
  "operator",
  "reviewer",
  "pi_admin",
  "read_only",
];

/** Roles allowed to POST review actions (§5.2). */
export const REVIEW_ROLES: readonly AppRole[] = ["reviewer", "pi_admin"];

export interface OidcConfig {
  issuer: string;
  clientId: string;
  clientSecret: string;
  redirectUri: string;
  scopes: string;
  roleClaim: string;
  roleMapping: Record<string, string>;
}

export interface SessionConfig {
  ttlHours: number;
  cookieName: string;
  cookieSecure: boolean;
  postLoginPath: string;
  loginStateTtlS: number;
}

export interface BffConfig {
  port: number;
  host: string;
  devUser: string;
  corsOrigins: string[];
  mockDir: string;
  /** Approach A (PHASE2_WEB_WIRING_SCOPE.md): where the candidate list comes from. */
  candidateSource: CandidateSourceMode;
  /** Resolved absolute path; required (non-null) when candidateSource === "file". */
  candidateFilePath: string | null;
  /** Append-only JSONL review journal; null -> in-memory mock journal. */
  reviewJournalPath: string | null;
  authMode: AuthMode;
  nodeEnv: string;
  /** null in dev mode (no IdP needed). */
  oidc: OidcConfig | null;
  session: SessionConfig;
}

const HERE = fileURLToPath(new URL(".", import.meta.url));

function intEnv(name: string, fallback: number): number {
  const raw = process.env[name];
  if (raw === undefined || raw.trim() === "") return fallback;
  const n = Number.parseInt(raw, 10);
  if (!Number.isInteger(n) || n <= 0) {
    throw new Error(`${name} must be a positive integer, got ${JSON.stringify(raw)}`);
  }
  return n;
}

function strEnv(name: string, fallback: string): string {
  const raw = process.env[name];
  return raw === undefined || raw.trim() === "" ? fallback : raw.trim();
}

function parseRoleMapping(raw: string | undefined): Record<string, string> {
  if (raw === undefined || raw.trim() === "") return {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch (exc) {
    throw new Error(`OIDC_ROLE_MAPPING_JSON is not valid JSON: ${(exc as Error).message}`);
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    throw new Error("OIDC_ROLE_MAPPING_JSON must be a JSON object");
  }
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
    if (typeof v !== "string") {
      throw new Error(`OIDC_ROLE_MAPPING_JSON[${JSON.stringify(k)}] must be a string`);
    }
    out[k] = v;
  }
  return out;
}

export interface LoadConfigOverrides {
  port?: number;
  host?: string;
  devUser?: string;
  corsOrigins?: string[];
  mockDir?: string;
  candidateSource?: CandidateSourceMode;
  candidateFilePath?: string;
  reviewJournalPath?: string;
  authMode?: AuthMode;
  nodeEnv?: string;
  oidcIssuer?: string;
  oidcClientId?: string;
  oidcClientSecret?: string;
  oidcRedirectUri?: string;
  oidcScopes?: string;
  sessionTtlHours?: number;
  postLoginPath?: string;
}

export function loadConfig(overrides: LoadConfigOverrides = {}): BffConfig {
  const nodeEnv = overrides.nodeEnv ?? process.env.NODE_ENV ?? "development";
  // Empty/whitespace AUTH_MODE counts as unset (consistent with strEnv);
  // the default is the secure "oidc" mode (fail closed, never a hole).
  const envAuthMode = process.env.AUTH_MODE?.trim();
  const authModeRaw = overrides.authMode ?? (envAuthMode ? envAuthMode : "oidc");
  if (authModeRaw !== "oidc" && authModeRaw !== "dev") {
    throw new Error(
      `AUTH_MODE must be 'oidc' or 'dev', got ${JSON.stringify(authModeRaw)}`,
    );
  }
  const authMode = authModeRaw as AuthMode;
  // D1/D6: dev mode is refused in production - no silent downgrade.
  if (authMode === "dev" && nodeEnv === "production") {
    throw new Error(
      "AUTH_MODE=dev is refused when NODE_ENV=production (PHASE2_OIDC_SCOPE.md D1/D6)",
    );
  }

  let oidc: OidcConfig | null = null;
  if (authMode === "oidc") {
    const issuer = overrides.oidcIssuer ?? process.env.OIDC_ISSUER;
    const clientId = overrides.oidcClientId ?? process.env.OIDC_CLIENT_ID;
    if (!issuer || !clientId) {
      throw new Error(
        "OIDC_ISSUER and OIDC_CLIENT_ID are required when AUTH_MODE=oidc " +
          "(set them, or use AUTH_MODE=dev explicitly outside production)",
      );
    }
    oidc = {
      issuer: issuer.replace(/\/$/, ""),
      clientId,
      clientSecret: overrides.oidcClientSecret ?? process.env.OIDC_CLIENT_SECRET ?? "",
      redirectUri:
        overrides.oidcRedirectUri ??
        process.env.OIDC_REDIRECT_URI ??
        "http://localhost:4000/api/v1/auth/callback",
      scopes: overrides.oidcScopes ?? process.env.OIDC_SCOPES ?? "openid profile email",
      roleClaim: process.env.OIDC_ROLE_CLAIM ?? "roles",
      roleMapping: parseRoleMapping(process.env.OIDC_ROLE_MAPPING_JSON),
    };
  }

  const mockDirRaw = process.env.MOCK_DATA_DIR ?? "src/mock";
  const mockDir = resolve(
    isAbsolute(mockDirRaw) ? mockDirRaw : resolve(HERE, "..", mockDirRaw),
  );

  // Approach A candidate source (PHASE2_WEB_WIRING_SCOPE.md D2/D3). Default
  // "mock" keeps existing behavior + tests unchanged; "file" requires an
  // explicit CANDIDATE_FILE_PATH (fail fast - never a silent empty list) and
  // is therefore also refused when NODE_ENV=production without that path.
  const candidateSourceRaw =
    overrides.candidateSource ?? process.env.CANDIDATE_SOURCE ?? "mock";
  if (candidateSourceRaw !== "mock" && candidateSourceRaw !== "file") {
    throw new Error(
      `CANDIDATE_SOURCE must be 'mock' or 'file', got ${JSON.stringify(candidateSourceRaw)}`,
    );
  }
  const candidateSource = candidateSourceRaw as CandidateSourceMode;
  let candidateFilePath: string | null = null;
  if (candidateSource === "file") {
    const rawPath = overrides.candidateFilePath ?? process.env.CANDIDATE_FILE_PATH;
    if (rawPath === undefined || rawPath.trim() === "") {
      throw new Error(
        "CANDIDATE_FILE_PATH is required when CANDIDATE_SOURCE=file " +
          "(point it at the integration harness output, e.g. out/candidate_integrated.json)",
      );
    }
    candidateFilePath = resolve(
      isAbsolute(rawPath) ? rawPath : resolve(HERE, "..", rawPath),
    );
  }
  const reviewJournalRaw =
    overrides.reviewJournalPath ?? process.env.REVIEW_JOURNAL_PATH;
  const reviewJournalPath =
    reviewJournalRaw !== undefined && reviewJournalRaw.trim() !== ""
      ? resolve(
          isAbsolute(reviewJournalRaw)
            ? reviewJournalRaw
            : resolve(HERE, "..", reviewJournalRaw),
        )
      : null;

  return {
    port: overrides.port ?? intEnv("BFF_PORT", 4000),
    host: overrides.host ?? process.env.BFF_HOST ?? "127.0.0.1",
    devUser: overrides.devUser ?? process.env.DEV_USER ?? "dev-reviewer",
    corsOrigins:
      overrides.corsOrigins ??
      (process.env.CORS_ORIGINS ?? "http://localhost:3000")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    mockDir: overrides.mockDir ?? mockDir,
    candidateSource,
    candidateFilePath,
    reviewJournalPath,
    authMode,
    nodeEnv,
    oidc,
    session: {
      ttlHours: overrides.sessionTtlHours ?? intEnv("SESSION_TTL_HOURS", 8),
      cookieName: strEnv("SESSION_COOKIE_NAME", "astra_session"),
      cookieSecure:
        process.env.SESSION_COOKIE_SECURE === "true" ||
        (process.env.SESSION_COOKIE_SECURE === undefined && nodeEnv === "production"),
      postLoginPath:
        overrides.postLoginPath ??
        process.env.POST_LOGIN_PATH ??
        "http://localhost:3000/candidates",
      loginStateTtlS: intEnv("LOGIN_STATE_TTL_S", 600),
    },
  };
}

function isAbsolute(p: string): boolean {
  return p.startsWith("/") || /^[A-Za-z]:[\\/]/.test(p);
}
