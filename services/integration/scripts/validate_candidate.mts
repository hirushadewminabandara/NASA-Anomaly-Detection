/**
 * Validates one or more section 4.5 candidate records against the REAL
 * web BFF zod schema - the actual services/web/bff/src/schemas/
 * candidate.ts imported through tsx, never a copy and never a
 * re-implementation (task R9).
 *
 * Usage: node <tsx cli> validate_candidate.mts <path.json>
 *
 * The JSON file may be:
 *   - a bare section 4.5 candidate record
 *   - an integration bundle with a "candidate" key
 *   - {"candidates": [...]} (multiple records)
 *   - a top-level array of records
 *
 * Exit codes: 0 = all records valid, 1 = at least one invalid (zod
 * issues printed to stderr), 2 = usage/IO error.
 */
import { readFileSync } from "node:fs";
import { candidateSchema } from "../../web/bff/src/schemas/candidate";

const path = process.argv[2];
if (!path) {
  console.error("usage: validate_candidate.mts <path.json>");
  process.exit(2);
}

let raw: unknown;
try {
  raw = JSON.parse(readFileSync(path, "utf-8"));
} catch (err) {
  console.error(
    `cannot read/parse ${path}: ${err instanceof Error ? err.message : String(err)}`,
  );
  process.exit(2);
}

function extractRecords(input: unknown): unknown[] {
  if (Array.isArray(input)) return input;
  if (input && typeof input === "object") {
    const obj = input as Record<string, unknown>;
    if (Array.isArray(obj["candidates"])) return obj["candidates"] as unknown[];
    if ("candidate" in obj) return [obj["candidate"]];
    return [input];
  }
  return [];
}

const records = extractRecords(raw);
if (records.length === 0) {
  console.error("no candidate records found in the input JSON");
  process.exit(1);
}

let ok = true;
records.forEach((rec, i) => {
  const result = candidateSchema.safeParse(rec);
  if (result.success) {
    console.log(`record ${i}: VALID`);
    return;
  }
  ok = false;
  console.error(`record ${i}: INVALID`);
  for (const issue of result.error.issues.slice(0, 30)) {
    const at = issue.path.length ? issue.path.join(".") : "<root>";
    console.error(`  - ${at}: ${issue.message}`);
  }
});

process.exit(ok ? 0 : 1);
