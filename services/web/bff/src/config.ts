/**
 * BFF configuration (task R14): every knob is an environment variable;
 * nothing relevant is hardcoded. Defaults are dev-mode conveniences.
 */

import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

export interface BffConfig {
  port: number;
  host: string;
  devUser: string;
  corsOrigins: string[];
  mockDir: string;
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

export function loadConfig(overrides: {
  port?: number;
  host?: string;
  devUser?: string;
  corsOrigins?: string[];
  mockDir?: string;
} = {}): BffConfig {
  const mockDirRaw = process.env.MOCK_DATA_DIR ?? "src/mock";
  const mockDir = resolve(
    // Relative MOCK_DATA_DIR resolves against the bff package root (src/..).
    isAbsolute(mockDirRaw) ? mockDirRaw : resolve(HERE, "..", mockDirRaw),
  );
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
  };
}

function isAbsolute(p: string): boolean {
  return resolve(p) === p && /^[A-Za-z]:[\\/]/.test(p) ? true : p.startsWith("/") || /^[A-Za-z]:[\\/]/.test(p);
}
