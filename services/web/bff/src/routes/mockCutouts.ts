/**
 * Mock cutout SVG route (task R6).
 *
 *   GET /api/v1/candidates/:id/cutouts/:kind   kind = science|reference|difference
 *
 * Returns an SVG document (text/svg+xml) representing a 64x64 cutout.
 * No PNG/JPEG assets exist or are committed (task AC7): the frontend
 * renders these endpoints directly via <img src>. Output is deterministic
 * per (candidate_id, kind) - see mock/cutouts.ts.
 */

import type { FastifyInstance } from "fastify";
import type { CandidateSource } from "../sources/types";
import { cutoutSvg, isCutoutKind } from "../mock/cutouts";
import { sendProblem } from "../lib/problem";

export function registerMockCutoutRoutes(
  app: FastifyInstance,
  store: CandidateSource,
): void {
  app.get<{ Params: { id: string; kind: string } }>(
    "/api/v1/candidates/:id/cutouts/:kind",
    async (req, reply) => {
      const { id, kind } = req.params;

      if (!isCutoutKind(kind)) {
        return sendProblem(reply, {
          status: 404,
          code: "CUTOUT_KIND_UNSUPPORTED",
          detail: `cutout kind must be one of science, reference, difference (got '${kind}')`,
          instance: req.url,
        });
      }

      const rec = store.get(id);
      if (rec === undefined) {
        return sendProblem(reply, {
          status: 404,
          code: "CANDIDATE_NOT_FOUND",
          detail: `no candidate with id '${id}'`,
          instance: req.url,
        });
      }

      reply.header("content-type", "text/svg+xml; charset=utf-8");
      reply.header("cache-control", "no-store");
      // Deterministic: no request-dependent state in the output.
      return reply.send(cutoutSvg(rec, kind));
    },
  );
}
