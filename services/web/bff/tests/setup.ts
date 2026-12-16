/**
 * Vitest global setup (Phase 2 Option C).
 *
 * The BFF test suite runs in DEV mode by default: the production default
 * is `oidc` (scope note D1), but dev mode is the explicit, IdP-free path
 * the existing route tests exercise. Individual OIDC tests override
 * `authMode` via buildApp options + a local mock IdP. NODE_ENV stays
 * "test" here (dev mode is refused only in production - D1/D6).
 */

process.env.AUTH_MODE="dev"
