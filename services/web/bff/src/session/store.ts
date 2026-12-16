/**
 * In-memory session store + cookie helpers (Phase 2 Option C).
 *
 * Opaque server-side sessions with a TTL (PHASE2_OIDC_SCOPE.md D3).
 * Persistence (Redis/DB) is deferred to TODO. The session id and the
 * per-session CSRF token are both random 256-bit values; the session
 * record never leaves the server except via the HttpOnly cookie (id)
 * and the authenticated session endpoint (CSRF token).
 */

import { randomToken } from "../oidc/client";

export interface Session {
  id: string;
  subject: string;
  email?: string;
  name?: string;
  roles: string[];
  csrfToken: string;
  createdAt: number; // epoch ms
  expiresAt: number; // epoch ms
}

export interface SessionInit {
  subject: string;
  email?: string;
  name?: string;
  roles: string[];
}

export class SessionStore {
  private readonly sessions = new Map<string, Session>();
  private readonly ttlMs: number;
  private readonly clock: () => number;

  constructor(ttlHours: number, clock: () => number = () => Date.now()) {
    if (ttlHours <= 0) throw new Error(`session TTL must be positive, got ${ttlHours}`);
    this.ttlMs = ttlHours * 3600 * 1000;
    this.clock = clock;
  }

  create(init: SessionInit): Session {
    const now = this.clock();
    const session: Session = {
      id: randomToken(32),
      subject: init.subject,
      email: init.email,
      name: init.name,
      roles: [...init.roles],
      csrfToken: randomToken(32),
      createdAt: now,
      expiresAt: now + this.ttlMs,
    };
    this.sessions.set(session.id, session);
    return session;
  }

  get(id: string | undefined): Session | null {
    if (!id) return null;
    const session = this.sessions.get(id);
    if (!session) return null;
    if (this.clock() >= session.expiresAt) {
      this.sessions.delete(id);
      return null;
    }
    return session;
  }

  destroy(id: string): void {
    this.sessions.delete(id);
  }

  /** Test/ops helper: number of live sessions. */
  get size(): number {
    return this.sessions.size;
  }

  clear(): void {
    this.sessions.clear();
  }
}

/** Parse a Cookie header into a name→value map (no dependency). */
export function parseCookies(header: string | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  if (!header) return out;
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx <= 0) continue;
    const name = part.slice(0, idx).trim();
    const value = part.slice(idx + 1).trim();
    if (name) out[name] = decodeURIComponent(value);
  }
  return out;
}

export interface CookieOptions {
  httpOnly?: boolean;
  sameSite?: "Lax" | "Strict" | "None";
  secure?: boolean;
  path?: string;
  maxAgeSeconds?: number;
}

/** Serialize a Set-Cookie value (RFC 6265 subset used here). */
export function serializeCookie(name: string, value: string, opts: CookieOptions = {}): string {
  const segments = [`${name}=${encodeURIComponent(value)}`];
  if (opts.maxAgeSeconds !== undefined) segments.push(`Max-Age=${Math.floor(opts.maxAgeSeconds)}`);
  if (opts.path) segments.push(`Path=${opts.path}`);
  if (opts.httpOnly !== false) segments.push("HttpOnly");
  if (opts.sameSite) segments.push(`SameSite=${opts.sameSite}`);
  if (opts.secure) segments.push("Secure");
  return segments.join("; ");
}
