/** Problem+JSON helper, downstream HTTP adapter, and public upload rate limiter. */
import crypto from "node:crypto";
import type { FastifyReply, FastifyRequest } from "fastify";
import { PUBLIC_UPLOAD_RATE_LIMIT, PUBLIC_UPLOAD_RATE_WINDOW_SEC } from "../config.js";
import { redis } from "./redis.js";
import { getCurrentCorrelationId, startClientSpan } from "./telemetry.js";

export interface SessionData {
  userId: string;
  tenantId?: string;
  accessToken: string;
  refreshToken: string;
  expiresAtMs: number;
  csrfToken: string;
}

export function problem(
  reply: FastifyReply,
  status: number,
  code: string,
  title: string,
  detail = "",
  corrId = crypto.randomUUID(),
) {
  return reply.code(status).type("application/problem+json").send({
    type: `https://srt.bank.example/errors/${code}`,
    title,
    status,
    detail,
    code,
    correlationId: corrId,
  });
}

export async function downstream(
  url: string,
  sess: SessionData | null,
  init: RequestInit = {},
  corrId?: string,
): Promise<{ status: number; body: any; etag: string | null }> {
  const resolvedCorrId = corrId ?? getCurrentCorrelationId() ?? crypto.randomUUID();
  const method = (init.method ?? "GET").toUpperCase();
  const span = startClientSpan(url, method);
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Correlation-Id": resolvedCorrId,
    traceparent: span.traceparent,
    ...(init.headers as Record<string, string> | undefined),
  };
  if (sess) {
    headers["Authorization"] = `Bearer ${sess.accessToken}`;
    if (sess.tenantId) headers["X-Tenant-Id"] = sess.tenantId;
  }
  let resp: Response;
  try {
    resp = await fetch(url, { ...init, headers });
  } catch (err) {
    span.finish(599, err);
    throw err;
  }
  span.finish(resp.status);
  const text = await resp.text();
  let parsed: any = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = { detail: text };
  }
  return { status: resp.status, body: parsed, etag: resp.headers.get("etag") };
}

export async function checkPublicUploadRateLimit(req: FastifyRequest, reply: FastifyReply): Promise<boolean> {
  const clientIp = (typeof req.headers["x-real-ip"] === "string" ? req.headers["x-real-ip"] : req.ip) || "unknown";
  const bucket = Math.floor(Date.now() / (PUBLIC_UPLOAD_RATE_WINDOW_SEC * 1000));
  const key = `srt:rl:pubupload:${clientIp}:${bucket}`;
  const count = await redis.incr(key);
  if (count === 1) {
    await redis.expire(key, PUBLIC_UPLOAD_RATE_WINDOW_SEC);
  }
  if (count > PUBLIC_UPLOAD_RATE_LIMIT) {
    reply.header("Retry-After", String(PUBLIC_UPLOAD_RATE_WINDOW_SEC));
    void problem(reply, 429, "ERR_RATE_LIMITED", "Too many requests", "Public upload rate limit exceeded; retry shortly.");
    return false;
  }
  return true;
}
