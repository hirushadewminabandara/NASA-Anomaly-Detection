/**
 * Offline mock OIDC provider (Phase 2 Option C; PHASE2_OIDC_SCOPE.md D7).
 *
 * A local Node http server serving the discovery doc, JWKS, /authorize
 * (auto-approve: records the PKCE challenge + nonce, redirects back with a
 * code) and /token (verifies the code_verifier against the recorded
 * challenge, then returns an ID token signed with an EPHEMERAL RSA keypair
 * generated in-test). No real network at test time.
 *
 * Failure-injection flags let the BFF callback tests exercise the rejection
 * paths (bad signature / nonce / audience, expired token) without a real
 * IdP. The PKCE check is real: the mock rejects a mismatched verifier, so
 * the BFF's S256 challenge is genuinely proven.
 */

import { createServer, type Server } from "node:http";
import {
  createSign,
  createHash,
  generateKeyPairSync,
  randomBytes,
  type JsonWebKey,
} from "node:crypto";
import type { AddressInfo } from "node:net";

function b64url(input: string | Buffer): string {
  return Buffer.from(input)
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

export interface MockIdpFlags {
  /** Corrupt the ID-token signature. */
  failSignature: boolean;
  /** Issue a token with the wrong nonce. */
  failNonce: boolean;
  /** Issue a token with the wrong audience. */
  failAud: boolean;
  /** Issue an already-expired token. */
  expireToken: boolean;
  /** Role claim values to embed in the ID token. */
  roles: string[];
}

export interface MockIdp {
  url: string;
  issuer: string;
  clientId: string;
  clientSecret: string;
  keyId: string;
  flags: MockIdpFlags;
  /** The query params of the most recent /authorize request. */
  lastAuthorize: URLSearchParams | null;
  /** Number of /token exchanges completed. */
  tokenExchanges: number;
  stop(): Promise<void>;
}

export async function startMockIdp(clientId = "astra-bff"): Promise<MockIdp> {
  const { publicKey, privateKey } = generateKeyPairSync("rsa", {
    modulusLength: 2048,
  });
  const keyId = "mock-key-1";
  const jwk = {
    ...(publicKey.export({ format: "jwk" }) as JsonWebKey),
    kid: keyId,
    use: "sig",
    alg: "RS256",
  };

  const clientSecret = "mock-c…cret";
  const flags: MockIdpFlags = {
    failSignature: false,
    failNonce: false,
    failAud: false,
    expireToken: false,
    roles: ["reviewer"],
  };

  interface PendingCode {
    challenge: string;
    nonce: string;
    redirectUri: string;
  }
  const codes = new Map<string, PendingCode>();
  const state = { lastAuthorize: null as URLSearchParams | null, tokenExchanges: 0 };

  let baseUrl = "";
  const server: Server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", baseUrl || "http://localhost");
    const send = (status: number, body: unknown, type = "application/json") => {
      res.statusCode = status;
      res.setHeader("content-type", type);
      res.end(typeof body === "string" ? body : JSON.stringify(body));
    };

    if (url.pathname === "/.well-known/openid-configuration") {
      send(200, {
        issuer: baseUrl,
        authorization_endpoint: `${baseUrl}/authorize`,
        token_endpoint: `${baseUrl}/token`,
        jwks_uri: `${baseUrl}/jwks`,
        response_types_supported: ["code"],
        grant_types_supported: ["authorization_code"],
        code_challenge_methods_supported: ["S256"],
      });
      return;
    }
    if (url.pathname === "/jwks") {
      send(200, { keys: [jwk] });
      return;
    }
    if (url.pathname === "/authorize") {
      state.lastAuthorize = url.searchParams;
      const code = randomBytes(16).toString("hex");
      codes.set(code, {
        challenge: url.searchParams.get("code_challenge") ?? "",
        nonce: url.searchParams.get("nonce") ?? "",
        redirectUri: url.searchParams.get("redirect_uri") ?? "",
      });
      // Auto-approve: redirect straight back with code + state.
      const redirectUri = url.searchParams.get("redirect_uri") ?? `${baseUrl}/callback`;
      const back = new URL(redirectUri);
      back.searchParams.set("code", code);
      back.searchParams.set("state", url.searchParams.get("state") ?? "");
      res.statusCode = 302;
      res.setHeader("location", back.toString());
      res.end();
      return;
    }
    if (url.pathname === "/token" && req.method === "POST") {
      let body = "";
      req.on("data", (chunk) => (body += chunk));
      req.on("end", () => {
        const form = new URLSearchParams(body);
        const code = form.get("code") ?? "";
        const verifier = form.get("code_verifier") ?? "";
        const pending = codes.get(code);
        if (!pending) {
          send(400, { error: "invalid_grant", error_description: "unknown code" });
          return;
        }
        // Real PKCE check: SHA256(verifier) must equal the recorded challenge.
        const expected = createHash("sha256").update(verifier).digest("base64url");
        if (expected !== pending.challenge) {
          send(400, { error: "invalid_grant", error_description: "pkce mismatch" });
          return;
        }
        codes.delete(code);
        state.tokenExchanges += 1;

        const now = Math.floor(Date.now() / 1000);
        const claims: Record<string, unknown> = {
          iss: baseUrl,
          aud: flags.failAud ? "wrong-audience" : clientId,
          sub: "mock-user-1",
          email: "astronomer@example.org",
          name: "Mock Astronomer",
          iat: now,
          exp: flags.expireToken ? now - 60 : now + 3600,
          nonce: flags.failNonce ? "wrong-nonce" : pending.nonce,
          roles: flags.roles,
        };
        const header = b64url(JSON.stringify({ alg: "RS256", kid: keyId, typ: "JWT" }));
        const payload = b64url(JSON.stringify(claims));
        let signature = createSign("RSA-SHA256")
          .update(`${header}.${payload}`)
          .sign(privateKey, "base64url");
        if (flags.failSignature) {
          signature = b64url(randomBytes(256)); // corrupt
        }
        send(200, {
          id_token: `${header}.${payload}.${signature}`,
          token_type: "Bearer",
          access_token: "mock-access-token",
          expires_in: 3600,
        });
      });
      return;
    }
    send(404, { error: "not_found" });
  });

  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (address === null || typeof address === "string") {
    throw new Error("mock IdP failed to bind a port");
  }
  baseUrl = `http://127.0.0.1:${address.port}`;

  return {
    url: baseUrl,
    issuer: baseUrl,
    clientId,
    clientSecret,
    keyId,
    flags,
    get lastAuthorize() {
      return state.lastAuthorize;
    },
    get tokenExchanges() {
      return state.tokenExchanges;
    },
    stop: () =>
      new Promise<void>((resolve, reject) => {
        server.close((err) => (err ? reject(err) : resolve()));
      }),
  };
}
