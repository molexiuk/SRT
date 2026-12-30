/** Problem+JSON helper, downstream HTTP adapter, and atomic Redis rate limiter. */
import crypto from "node:crypto";
import type { FastifyReply } from "fastify";
import { DOWNSTREAM_MAX_BYTES, DOWNSTREAM_TIMEOUT_MS } from "../config.js";
import { redis } from "./redis.js";
import { getCurrentCorrelationId, startClientSpan } from "./telemetry.js";

const RATE_LIMIT_LUA = `
local current = redis.call("INCR", KEYS[1])
if current == 1 then
  redis.call("EXPIRE", KEYS[1], ARGV[1])
end
local ttl = redis.call("TTL", KEYS[1])
if ttl < 0 then
  redis.call("EXPIRE", KEYS[1], ARGV[1])
  ttl = tonumber(ARGV[1])
end
return {current, ttl}
`;

export interface RateLimitResult {
  allowed: boolean;
  remaining: number;
  retryAfterSec: number;
}

export async function checkRateLimit(
  key: string,
  maxRequests: number,
  windowSec: number,
): Promise<RateLimitResult> {
  const res = (await redis.eval(RATE_LIMIT_LUA, 1, key, String(windowSec))) as [number | string, number | string];
  const count = Number(res[0]);
  const ttl = Math.max(1, Number(res[1]));
  return {
    allowed: count <= maxRequests,
    remaining: Math.max(0, maxRequests - count),
    retryAfterSec: ttl,
  };
}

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
    "X-Correlation-Id": resolvedCorrId,
    traceparent: span.traceparent,
    ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}),
    ...(init.headers as Record<string, string> | undefined),
  };
  if (sess) {
    headers["Authorization"] = `Bearer ${sess.accessToken}`;
    if (sess.tenantId) headers["X-Tenant-Id"] = sess.tenantId;
  }
  let resp: Response;
  try {
    resp = await fetch(url, {
      ...init,
      headers,
      signal: init.signal ?? AbortSignal.timeout(DOWNSTREAM_TIMEOUT_MS),
    });
  } catch (err) {
    span.finish(599, err);
    throw err;
  }
  span.finish(resp.status);
  const contentLen = Number(resp.headers.get("content-length") ?? "0");
  if (contentLen > DOWNSTREAM_MAX_BYTES) {
    throw new Error("Downstream response exceeded size cap");
  }
  const reader = resp.body?.getReader();
  let text = "";
  if (reader) {
    const chunks: Uint8Array[] = [];
    let total = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > DOWNSTREAM_MAX_BYTES) {
        await reader.cancel();
        throw new Error("Downstream response exceeded size cap");
      }
      chunks.push(value);
    }
    text = Buffer.concat(chunks).toString("utf8");
  } else {
    text = await resp.text();
  }
  let parsed: any = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = { detail: text };
  }
  return { status: resp.status, body: parsed, etag: resp.headers.get("etag") };
}
