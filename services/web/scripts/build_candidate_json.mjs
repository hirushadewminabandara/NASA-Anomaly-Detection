#!/usr/bin/env node
/**
 * build_candidate_json.mjs - produce the candidate JSON that the BFF file
 * source (CANDIDATE_SOURCE=file) serves, from the REAL integration harness.
 *
 * Approach A (PHASE2_WEB_WIRING_SCOPE.md): this is the fixture-producing
 * command that proves the web UI consumes real pipeline output. It runs the
 * integration harness (services/integration - fixture-driven, NO network),
 * reads its candidate bundle, extracts the assembled section-4.5 candidate
 * record, and writes it as a JSON array to services/web/out/candidate_integrated.json.
 *
 * The harness emits a BUNDLE (detections, score, crossmatch result, triage
 * decision, the assembled candidate record, zod result, config hashes); the
 * BFF file source consumes bare candidate records, so this script extracts
 * the `candidate` key and rewrites it as an array.
 *
 * Then run the BFF with:
 *   CANDIDATE_SOURCE=file \
 *   CANDIDATE_FILE_PATH=<repo>/services/web/out/candidate_integrated.json \
 *   REVIEW_JOURNAL_PATH=<gitignored>/.local/review_actions.jsonl   (optional)
 *
 * Usage: node scripts/build_candidate_json.mjs   (from services/web)
 */
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(new URL(".", import.meta.url))); // services/web/scripts
const WEB = resolve(HERE, ".."); // services/web
const REPO = resolve(WEB, "../.."); // repo root
const INTEGRATION = join(REPO, "services", "integration");
const BUNDLE = join(INTEGRATION, "out", "candidate_integrated.json");
const OUT_DIR = join(WEB, "out");
const OUT = join(OUT_DIR, "candidate_integrated.json");

// 1. Run the harness (fixture-driven default scenario; no network).
console.log("running the integration harness (services/integration) ...");
// Spawn uv directly (no shell): shell:true would route through cmd.exe, which
// is not reliably spawnable in every Windows sandbox. uv.exe resolves via PATH.
const run = spawnSync(
  "uv",
  ["run", "--extra", "dev", "python", "-m", "integration", "--config", "config.example.yaml"],
  { cwd: INTEGRATION, stdio: "inherit" },
);
if (run.error || run.status !== 0) {
  console.error(
    `integration harness failed (exit ${run.status ?? "n/a"}: ` +
      `${run.error ? run.error.message : "signal"}). Is the integration venv set up? ` +
      "(cd services/integration && uv sync --extra dev)",
  );
  process.exit(run.status ?? 1);
}

// 2. Read the bundle + extract the assembled candidate record.
if (!existsSync(BUNDLE)) {
  console.error(`harness output not found: ${BUNDLE}`);
  process.exit(1);
}
const bundle = JSON.parse(readFileSync(BUNDLE, "utf8"));
const record = bundle.candidate !== undefined ? bundle.candidate : bundle;
const records = Array.isArray(record) ? record : [record];
if (records.length === 0 || records[0] === null || records[0] === undefined) {
  console.error("harness produced no candidate record (empty scenario?).");
  process.exit(1);
}

// 3. Write the array the BFF file source reads.
mkdirSync(OUT_DIR, { recursive: true });
writeFileSync(OUT, `${JSON.stringify(records, null, 2)}\n`, "utf8");
console.log(`wrote ${records.length} candidate record(s) -> ${OUT}`);
console.log(`serve it with: CANDIDATE_SOURCE=file CANDIDATE_FILE_PATH="${OUT}"`);