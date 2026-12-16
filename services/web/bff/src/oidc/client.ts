/**
 * OIDC client (Phase 2 Option C) - Node built-ins ONLY.
 *
 * Authorization Code + PKCE (S256): discovery, authorize-URL building,
 * server-side token exchange, JWKS fetch + cache, and ID-token
 * verification (issuer / audience / exp / iat / nonce / RS256 signature
 * via `node:crypto`). The client_secret never leaves the server.
 *
 * No new npm dependency: `node:crypto` (PKCE, JWK import, JWT verify) +
 * the global `fetch` (Node >= 18). See PHASE2_OIDC_SCOPE.md D2/D3.
 */

import {
  createHash,
  createPublicKey,
  randomBytes,
  verify as cryptoVerify,
} from "node:crypto";

export class OidcError extends Error {
  readonly code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

export interface OidcClientConfig {
  issuer: string;
  clientId: string;
  clientSecret: string;
  redirectUri: string;
  scopes: string;
}

export interface DiscoveryDoc {
  issuer: string;
  authorization_endpoint: string;
  token_endpoint: string;
  jwks_uri: string;
}

export interface Jwk {
  kty: string;
  kid?: string;
  use?: string;
  alg?: string;
  n?: string;
  e?: string;
  [k: string]: unknown;
}

export interface IdTokenClaims {
  iss: string;
  aud: string | string[];
  exp: number;
  iat: number;
  nonce?: string;
  sub: string;
  email?: string;
  name?: string;
  [claim: string]: unknown;
}

export interface PkcePair {
  verifier: string;
  challenge: string;
}

/** base64url (no padding) - the JWT/PKCE encoding. */
export function base64url(buf: Buffer | string): string {
  return Buffer.from(buf)
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

/** Cryptographically random URL-safe token (state / nonce / CSRF). */
export function randomToken(bytes = 32): string {
  return base64url(randomBytes(bytes));
}

/** PKCE S256: verifier (43-128 chars) + challenge = base64url(SHA256(v)). */
export function generatePkce(): PkcePair {
  const verifier = base64url(randomBytes(32)); // 43 chars, within 43-128
  const challenge = base64url(createHash("sha256").update(verifier).digest());
  return { verifier, challenge };
}

function b64urlDecode(segment: string): string {
  return Buffer.from(segment.replace(/-/g, "+").replace(/_/g, "/"), "base64").toString(
    "utf8",
  );
}

export class OidcClient {
  private readonly cfg: OidcClientConfig;
  private discoveryCache: DiscoveryDoc | null = null;
  private jwksCache: { keys: Jwk[]; fetchedAt: number } | null = null;
  private readonly fetchImpl: typeof fetch;

  constructor(cfg: OidcClientConfig, fetchImpl: typeof fetch = fetch) {
    this.cfg = cfg;
    this.fetchImpl = fetchImpl;
  }

  /** Discovery document (cached). */
  async discovery(): Promise<DiscoveryDoc> {
    if (this.discoveryCache) return this.discoveryCache;
    const url = `${this.cfg.issuer}/.well-known/openid-configuration`;
    let res: Response;
    try {
      res = await this.fetchImpl(url);
    } catch (exc) {
      throw new OidcError("discovery_network", `discovery fetch failed: ${(exc as Error).message}`);
    }
    if (!res.ok) {
      throw new OidcError("discovery_http", `discovery returned HTTP ${res.status}`);
    }
    const doc = (await res.json()) as DiscoveryDoc;
    if (doc.issuer !== this.cfg.issuer) {
      throw new OidcError("discovery_issuer", `discovery issuer ${doc.issuer} != configured ${this.cfg.issuer}`);
    }
    if (!doc.authorization_endpoint || !doc.token_endpoint || !doc.jwks_uri) {
      throw new OidcError("discovery_incomplete", "discovery doc missing endpoints");
    }
    this.discoveryCache = doc;
    return doc;
  }

  /** Authorize URL for the login redirect (response_mode=query, S256). */
  async authorizeUrl(params: {
    state: string;
    nonce: string;
    codeChallenge: string;
  }): Promise<string> {
    const doc = await this.discovery();
    const qs = new URLSearchParams({
      response_type: "code",
      response_mode: "query",
      client_id: this.cfg.clientId,
      redirect_uri: this.cfg.redirectUri,
      scope: this.cfg.scopes,
      state: params.state,
      nonce: params.nonce,
      code_challenge: params.codeChallenge,
      code_challenge_method: "S256",
    });
    return `${doc.authorization_endpoint}?${qs.toString()}`;
  }

  /** Server-side code exchange (client_secret stays server-side). */
  async exchangeCode(code: string, codeVerifier: string): Promise<{ id_token: string; access_token?: string }> {
    const doc = await this.discovery();
    const form = new URLSearchParams({
      grant_type: "authorization_code",
      code,
      redirect_uri: this.cfg.redirectUri,
      client_id: this.cfg.clientId,
      client_secret: this.cfg.clientSecret,
      code_verifier: codeVerifier,
    });
    let res: Response;
    try {
      res = await this.fetchImpl(doc.token_endpoint, {
        method: "POST",
        headers: { "content-type": "application/x-www-form-urlencoded", accept: "application/json" },
        body: form.toString(),
      });
    } catch (exc) {
      throw new OidcError("token_network", `token exchange failed: ${(exc as Error).message}`);
    }
    if (!res.ok) {
      throw new OidcError("token_http", `token endpoint returned HTTP ${res.status}`);
    }
    const body = (await res.json()) as { id_token?: string; access_token?: string };
    if (!body.id_token) {
      throw new OidcError("token_no_id_token", "token response carries no id_token");
    }
    return { id_token: body.id_token, access_token: body.access_token };
  }

  /** JWKS (cached). */
  async jwks(): Promise<Jwk[]> {
    if (this.jwksCache && Date.now() - this.jwksCache.fetchedAt < 10 * 60 * 1000) {
      return this.jwksCache.keys;
    }
    const doc = await this.discovery();
    let res: Response;
    try {
      res = await this.fetchImpl(doc.jwks_uri);
    } catch (exc) {
      throw new OidcError("jwks_network", `JWKS fetch failed: ${(exc as Error).message}`);
    }
    if (!res.ok) {
      throw new OidcError("jwks_http", `JWKS endpoint returned HTTP ${res.status}`);
    }
    const set = (await res.json()) as { keys?: Jwk[] };
    if (!Array.isArray(set.keys)) {
      throw new OidcError("jwks_shape", "JWKS response has no keys array");
    }
    this.jwksCache = { keys: set.keys, fetchedAt: Date.now() };
    return set.keys;
  }

  /**
   * Verify an ID token: RS256 signature (JWKS by kid), iss, aud (contains
   * clientId), exp, iat (not future), nonce. Throws OidcError on any
   * failure - the callback maps these to 401 problem+json.
   */
  async verifyIdToken(
    idToken: string,
    expectedNonce: string,
    nowSeconds: number = Math.floor(Date.now() / 1000),
  ): Promise<IdTokenClaims> {
    const parts = idToken.split(".");
    if (parts.length !== 3) {
      throw new OidcError("id_token_shape", "ID token is not a JWT (expected 3 segments)");
    }
    const [h64, p64, s64] = parts;
    let header: { alg?: string; kid?: string; typ?: string };
    let claims: IdTokenClaims;
    try {
      header = JSON.parse(b64urlDecode(h64));
      claims = JSON.parse(b64urlDecode(p64)) as IdTokenClaims;
    } catch {
      throw new OidcError("id_token_decode", "ID token segments are not valid JSON");
    }
    if ((header.alg ?? "").toUpperCase() !== "RS256") {
      throw new OidcError("id_token_alg", `unsupported ID token alg ${JSON.stringify(header.alg)} (RS256 required)`);
    }

    // Signature via JWKS (Node crypto JWK import - no dependency).
    const keys = await this.jwks();
    const jwk = header.kid
      ? keys.find((k) => k.kid === header.kid)
      : keys.find((k) => k.kty === "RSA" && k.use !== "enc");
    if (!jwk) {
      throw new OidcError("id_token_no_key", `no JWKS key matches kid ${JSON.stringify(header.kid)}`);
    }
    let publicKey;
    try {
      publicKey = createPublicKey({ key: jwk as never, format: "jwk" });
    } catch (exc) {
      throw new OidcError("id_token_jwk", `JWK import failed: ${(exc as Error).message}`);
    }
    const signatureOk = cryptoVerify(
      "RSA-SHA256",
      Buffer.from(`${h64}.${p64}`, "utf8"),
      publicKey,
      Buffer.from(s64, "base64url"),
    );
    if (!signatureOk) {
      throw new OidcError("id_token_signature", "ID token signature verification failed");
    }

    // Claim validation (E2: every check is explicit, never silent).
    if (claims.iss !== this.cfg.issuer) {
      throw new OidcError("id_token_iss", `issuer ${JSON.stringify(claims.iss)} != ${JSON.stringify(this.cfg.issuer)}`);
    }
    const aud = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
    if (!aud.includes(this.cfg.clientId)) {
      throw new OidcError("id_token_aud", `audience does not include ${JSON.stringify(this.cfg.clientId)}`);
    }
    if (typeof claims.exp !== "number" || claims.exp <= nowSeconds) {
      throw new OidcError("id_token_exp", `ID token expired (exp ${claims.exp} <= now ${nowSeconds})`);
    }
    if (typeof claims.iat !== "number" || claims.iat > nowSeconds + 60) {
      throw new OidcError("id_token_iat", `ID token iat ${claims.iat} is not valid (now ${nowSeconds})`);
    }
    if (claims.nonce !== expectedNonce) {
      throw new OidcError("id_token_nonce", "ID token nonce mismatch");
    }
    if (!claims.sub) {
      throw new OidcError("id_token_sub", "ID token has no sub claim");
    }
    return claims;
  }
}
