/**
 * Role mapping (Phase 2 Option C, PHASE2_OIDC_SCOPE.md D4; parent §11.1).
 *
 * Maps OIDC claim values to the app roles (operator, reviewer, pi_admin,
 * read_only). The parent's `reader` maps to `read_only`. Fail closed: no
 * recognized role claim -> read_only, never silently reviewer.
 */

import { APP_ROLES } from "./config";
import type { IdTokenClaims } from "./oidc/client";

export function mapRoles(
  claims: IdTokenClaims,
  roleClaim: string,
  roleMapping: Record<string, string>,
): string[] {
  const raw = claims[roleClaim];
  const values: unknown[] = Array.isArray(raw)
    ? raw
    : raw !== undefined && raw !== null
      ? [raw]
      : [];
  const mapped = new Set<string>();
  for (const v of values) {
    const key = String(v);
    // Explicit mapping JSON wins (claim value -> app role).
    const viaMapping = roleMapping[key];
    if (viaMapping && (APP_ROLES as readonly string[]).includes(viaMapping)) {
      mapped.add(viaMapping);
      continue;
    }
    const lower = key.toLowerCase();
    if (lower === "reader") {
      mapped.add("read_only"); // parent §11.1 reader -> app read_only
      continue;
    }
    if ((APP_ROLES as readonly string[]).includes(lower)) {
      mapped.add(lower);
    }
  }
  if (mapped.size === 0) mapped.add("read_only"); // fail closed (D4)
  return [...mapped];
}
