/** HttpOnly Redis session management, JWT auto-refresh, CSRF, and permission guards. */
import crypto from "node:crypto";
import type { FastifyReply, FastifyRequest } from "fastify";
import { DOWNSTREAM_TIMEOUT_MS, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, SESSION_COOKIE, SESSION_TTL_SEC, URLS } from "../config.js";
import { downstream, problem, type SessionData } from "./http.js";
import { redis } from "./redis.js";
import { isValidSid } from "./validation.js";

export type { SessionData };

function safeEqualToken(a: string, b: string): boolean {
  const bufA = Buffer.from(a, "utf8");
  const bufB = Buffer.from(b, "utf8");
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

export async function getSession(req: FastifyRequest): Promise<{ id: string; data: SessionData } | null> {
  const sid = req.cookies[SESSION_COOKIE];
  if (!isValidSid(sid)) return null;
  const raw = await redis.get(`srt:sess:${sid}`);
  if (!raw) return null;
  const data = JSON.parse(raw) as SessionData;

  // Refresh short-lived JWT automatically when within 30s of expiry
  if (Date.now() > data.expiresAtMs - 30_000) {
    const form = new URLSearchParams({ grant_type: "refresh_token", refresh_token: data.refreshToken });
    const basicAuth = Buffer.from(`${OIDC_CLIENT_ID}:${OIDC_CLIENT_SECRET}`, "utf8").toString("base64");
    const resp = await fetch(`${URLS.identity}/oauth/token`, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        Authorization: `Basic ${basicAuth}`,
      },
      body: form.toString(),
      signal: AbortSignal.timeout(DOWNSTREAM_TIMEOUT_MS),
    });
    if (!resp.ok) {
      await redis.del(`srt:sess:${sid}`);
      return null;
    }
    const tok = (await resp.json()) as { access_token: string; refresh_token?: string; expires_in: number };
    data.accessToken = tok.access_token;
    if (tok.refresh_token) data.refreshToken = tok.refresh_token;
    data.expiresAtMs = Date.now() + tok.expires_in * 1000;
    await redis.set(`srt:sess:${sid}`, JSON.stringify(data), "EX", SESSION_TTL_SEC);
  }
  return { id: sid, data };
}

export async function requireSession(
  req: FastifyRequest,
  reply: FastifyReply,
  requireCsrf = false,
): Promise<SessionData | null> {
  const sess = await getSession(req);
  if (!sess) {
    void problem(reply, 401, "ERR_UNAUTHENTICATED", "Authentication required");
    return null;
  }
  if (requireCsrf) {
    const headerCsrf = String(req.headers["x-csrf-token"] ?? "");
    if (!headerCsrf || !safeEqualToken(headerCsrf, sess.data.csrfToken)) {
      void problem(reply, 403, "ERR_CSRF_INVALID", "Missing or invalid CSRF token");
      return null;
    }
  }
  return sess.data;
}
