/**
 * Mock OIDC provider for E2E (Phase 2 Option C; PHASE2_OIDC_SCOPE.md D7).
 *
 * A standalone Node http server (no dependencies) serving the discovery
 * doc, JWKS, /authorize (auto-approve: records the PKCE challenge + nonce,
 * redirects back with a code) and /token (verifies the code_verifier
 * against the recorded challenge, then returns an ID token signed with an
 * EPHEMERAL RSA keypair generated at startup). No real network / real IdP.
 *
 * Started by playwright.config.ts as a webServer entry; the BFF runs in
 * oidc mode pointed at this issuer. Listens on all interfaces so the
 * `localhost` issuer resolves over IPv4 or IPv6.
 */

import { createServer } from "node:http";
import {
  createSign,
  createHash,
  generateKeyPairSync,
  randomBytes,
} from "node:crypto";

const PORT = Number(process.env.MOCK_IDP_PORT ?? 4100);
const CLIENT_ID = process.env.MOCK_IDP_CLIENT_ID ?? "astra-bff";
const ISSUER = `http://localhost:${PORT}`;
const ROLES = (process.env.MOCK_IDP_ROLES ?? "reviewer")
  .split(",")
  .map((r) => r.trim())
  .filter(Boolean);

const { publicKey, privateKey } = generateKeyPairSync("rsa", {
  modulusLength: 2048,
});
const keyId = "mock-e2e-key";
const jwk = {
  ...publicKey.export({ format: "jwk" }),
  kid: keyId,
  use: "sig",
  alg: "RS256",
};

const b64url = (value) =>
  Buffer.from(value)
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");

/** code -> { challenge, nonce, redirectUri } */
const codes = new Map();

const server = createServer((req, res) => {
  const url = new URL(req.url ?? "/", ISSUER);
  const send = (status, body, type = "application/json") => {
    res.statusCode = status;
    res.setHeader("content-type", type);
    res.end(typeof body === "string" ? body : JSON.stringify(body));
  };

  if (url.pathname === "/.well-known/openid-configuration") {
    send(200, {
      issuer: ISSUER,
      authorization_endpoint: `${ISSUER}/authorize`,
      token_endpoint: `${ISSUER}/token`,
      jwks_uri: `${ISSUER}/jwks`,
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
    const code = randomBytes(16).toString("hex");
    codes.set(code, {
      challenge: url.searchParams.get("code_challenge") ?? "",
      nonce: url.searchParams.get("nonce") ?? "",
      redirectUri: url.searchParams.get("redirect_uri") ?? "",
    });
    // Auto-approve: redirect straight back with code + state.
    const redirectUri =
      url.searchParams.get("redirect_uri") || `${ISSUER}/callback`;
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
      const pending = codes.get(code);
      if (!pending) {
        send(400, { error: "invalid_grant", error_description: "unknown code" });
        return;
      }
      // Real PKCE check: SHA256(verifier) must equal the recorded challenge.
      const expected = createHash("sha256")
        .update(form.get("code_verifier") ?? "")
        .digest("base64url");
      if (expected !== pending.challenge) {
        send(400, {
          error: "invalid_grant",
          error_description: "pkce mismatch",
        });
        return;
      }
      codes.delete(code);

      const now = Math.floor(Date.now() / 1000);
      const claims = {
        iss: ISSUER,
        aud: CLIENT_ID,
        sub: "e2e-user",
        email: "reviewer@example.org",
        name: "E2E Reviewer",
        iat: now,
        exp: now + 3600,
        nonce: pending.nonce,
        roles: ROLES,
      };
      const header = b64url(
        JSON.stringify({ alg: "RS256", kid: keyId, typ: "JWT" }),
      );
      const payload = b64url(JSON.stringify(claims));
      const signature = createSign("RSA-SHA256")
        .update(`${header}.${payload}`)
        .sign(privateKey, "base64url");
      send(200, {
        id_token: `${header}.${payload}.${signature}`,
        token_type: "Bearer",
        access_token: "e2e-access-token",
        expires_in: 3600,
      });
    });
    return;
  }
  send(404, { error: "not_found" });
});

server.listen(PORT, () => {
  console.log(
    `mock OIDC IdP listening on ${ISSUER} (client_id=${CLIENT_ID}, roles=${ROLES.join(",")})`,
  );
});
