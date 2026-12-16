/**
 * Deterministic SVG cutout generator (task R6).
 *
 * 64x64 simulated cutouts, no binary assets (task AC7):
 *   - science:    grid + simulated Gaussian source at the candidate
 *                 position; brightness scales with combined SNR.
 *                 Artifact candidates (ARTIFACT_CLOSED / COSMIC_RAY_STREAK
 *                 quality flag) show a cosmic-ray streak instead.
 *   - reference:  grid + faint seeded background stars, no source.
 *   - difference: science - reference -> the positive source (or a faint
 *                 streak remnant for artifacts).
 * Output is seeded by (candidate_id, kind) so it is byte-identical per
 * candidate across requests (task R6 determinism).
 */

import type { CandidateRecord } from "../types";

export type CutoutKind = "science" | "reference" | "difference";

const KINDS: readonly string[] = ["science", "reference", "difference"];

export function isCutoutKind(kind: string): kind is CutoutKind {
  return KINDS.includes(kind);
}

/** FNV-1a string hash -> 32-bit seed. */
function hashString(s: string): number {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h >>> 0;
}

/** mulberry32 PRNG - small, fast, deterministic. */
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const SIZE = 64;
const BG = "#0a0f1e";
const GRID = "#1e293b";
const SOURCE = "#7dd3fc";
const STAR = "#475569";
const STREAK = "#e0f2fe";

function isArtifact(rec: CandidateRecord): boolean {
  return (
    rec.status === "ARTIFACT_CLOSED" ||
    rec.detection_summary.quality_flags.includes("COSMIC_RAY_STREAK")
  );
}

function grid(): string {
  const lines: string[] = [];
  for (let p = 8; p < SIZE; p += 8) {
    lines.push(
      `<line x1="${p}" y1="0" x2="${p}" y2="${SIZE}" stroke="${GRID}" stroke-width="0.4" opacity="0.7"/>`,
      `<line x1="0" y1="${p}" x2="${SIZE}" y2="${p}" stroke="${GRID}" stroke-width="0.4" opacity="0.7"/>`,
    );
  }
  return lines.join("");
}

function gaussRings(x: number, y: number, intensity: number): string {
  // Concentric circles approximating a Gaussian PSF; opacity ~ brightness.
  const rings: Array<[number, number]> = [
    [1.4, 1.0],
    [2.8, 0.55],
    [4.6, 0.28],
    [7.0, 0.12],
  ];
  return rings
    .map(
      ([r, o]) =>
        `<circle cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="${r.toFixed(
          2,
        )}" fill="${SOURCE}" opacity="${(o * intensity).toFixed(3)}"/>`,
    )
    .join("");
}

function backgroundStars(rnd: () => number, count: number): string {
  const out: string[] = [];
  for (let i = 0; i < count; i++) {
    const x = 4 + rnd() * (SIZE - 8);
    const y = 4 + rnd() * (SIZE - 8);
    const r = 0.5 + rnd() * 0.9;
    out.push(
      `<circle cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="${r.toFixed(
        2,
      )}" fill="${STAR}" opacity="${(0.3 + rnd() * 0.4).toFixed(2)}"/>`,
    );
  }
  return out.join("");
}

function streak(opacity: number): string {
  // Cosmic-ray streak: a bright diagonal with a couple of segments.
  return (
    `<line x1="9" y1="53" x2="53" y2="13" stroke="${STREAK}" stroke-width="1.6" ` +
    `opacity="${(opacity * 0.9).toFixed(2)}" stroke-linecap="round"/>` +
    `<line x1="20" y1="47" x2="30" y2="38" stroke="${STREAK}" stroke-width="3" ` +
    `opacity="${opacity.toFixed(2)}" stroke-linecap="round"/>`
  );
}

export function cutoutSvg(rec: CandidateRecord, kind: CutoutKind): string {
  const rnd = mulberry32(hashString(`${rec.candidate_id}:${kind}`));
  const artifact = isArtifact(rec);
  // Source position: seeded, kept off the borders.
  const sx = 16 + rnd() * 32;
  const sy = 16 + rnd() * 32;
  // Brightness scales with combined SNR (task R6), clamped to a visible range.
  const intensity = Math.min(1, Math.max(0.25, rec.detection_summary.combined_snr / 25));

  let body = "";
  if (kind === "science") {
    body = artifact ? streak(intensity) : gaussRings(sx, sy, intensity);
  } else if (kind === "reference") {
    // Stacked reference: background stars only, no candidate source.
    body = backgroundStars(rnd, 7);
  } else {
    // difference = science - reference: the positive source survives.
    body = artifact
      ? streak(intensity * 0.35)
      : gaussRings(sx, sy, Math.min(1, intensity * 1.15));
  }

  const title =
    kind === "science"
      ? artifact
        ? `${rec.candidate_id} science cutout (simulated): cosmic-ray artifact`
        : `${rec.candidate_id} science cutout (simulated Gaussian source)`
      : kind === "reference"
        ? `${rec.candidate_id} reference cutout (simulated stacked reference)`
        : `${rec.candidate_id} difference cutout (simulated, science - reference)`;

  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${SIZE} ${SIZE}" ` +
    `width="128" height="128" role="img" aria-label="${title}">` +
    `<title>${title}</title>` +
    `<rect x="0" y="0" width="${SIZE}" height="${SIZE}" fill="${BG}"/>` +
    grid() +
    body +
    `</svg>`
  );
}
