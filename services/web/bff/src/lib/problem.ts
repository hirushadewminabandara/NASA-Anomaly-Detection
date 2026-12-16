/**
 * application/problem+json helpers (parent section 5.1: errors carry
 * type, title, status, detail, instance, code, trace_id).
 */

import { randomUUID } from "node:crypto";
import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";

const TITLES: Record<number, string> = {
  400: "Bad Request",
  401: "Unauthorized",
  403: "Forbidden",
  404: "Not Found",
  409: "Conflict",
  422: "Unprocessable Content",
  500: "Internal Server Error",
};

export interface ProblemInit {
  status: number;
  code: string;
  detail: string;
  instance: string;
  /** Optional explicit title (overrides the status-derived default). */
  title?: string;
  /** Extra fields merged into the body (e.g. current_version, candidate). */
  extra?: Record<string, unknown>;
}

export function problemBody(init: ProblemInit): Record<string, unknown> {
  return {
    type: "about:blank",
    title: init.title ?? TITLES[init.status] ?? "Error",
    status: init.status,
    detail: init.detail,
    instance: init.instance,
    code: init.code,
    trace_id: randomUUID(),
    ...init.extra,
  };
}

export function sendProblem(
  reply: FastifyReply,
  init: ProblemInit,
): FastifyReply {
  return reply.status(init.status).type("application/problem+json").send(problemBody(init));
}

/** Wire the global error + not-found handlers to problem+json.
 *  Fastify body-parse failures (FST_ERR_CTP_*) map to 422 INVALID_BODY
 *  (task R1: invalid body -> 422). */
export function registerProblemHandling(app: FastifyInstance): void {
  app.setErrorHandler(
    (
      err: { statusCode?: number; code?: string; message: string },
      req: FastifyRequest,
      reply: FastifyReply,
    ) => {
    let status = Number(err.statusCode ?? 500);
    let code = String(err.code ?? "INTERNAL");
    if (status === 400 && code.startsWith("FST_ERR_CTP")) {
      status = 422;
      code = "INVALID_BODY";
    } else if (status === 404) {
      code = "NOT_FOUND";
    } else if (status >= 500) {
      code = "INTERNAL";
      // Log real server errors; do not leak internals in the body.
      req.log.error(err);
    }
    void sendProblem(reply, {
      status,
      code,
      detail: status >= 500 ? "internal server error" : err.message,
      instance: req.url,
    });
  });

  app.setNotFoundHandler((req: FastifyRequest, reply: FastifyReply) => {
    void sendProblem(reply, {
      status: 404,
      code: "NOT_FOUND",
      detail: `no route for ${req.method} ${req.url}`,
      instance: req.url,
    });
  });
}
