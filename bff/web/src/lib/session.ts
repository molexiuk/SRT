/** HttpOnly Redis session management, JWT auto-refresh, CSRF, and permission guards. */
import type { FastifyReply, FastifyRequest } from "fastify";
import { SESSION_COOKIE, SESSION_TTL_SEC, URLS } from "../config.js";
import { downstream, problem, type SessionData } from "./http.js";
import { redis } from "./redis.js";

export type { SessionData };

export async function getSession(req: FastifyRequest): Promise<{ id: string; data: SessionData } | null> {
  const sid = req.cookies[SESSION_COOKIE];
  if (!sid) return null;
  const raw = await redis.get(`srt:sess:${sid}`);
  if (!raw) return null;
  const data = JSON.parse(raw) as SessionData;

  // Refresh short-lived JWT automatically when within 30s of expiry
  if (Date.now() > data.expiresAtMs - 30_000) {
    const form = new URLSearchParams({ grant_type: "refresh_token", refresh_token: data.refreshToken });
    const resp = await fetch(`${URLS.identity}/oauth/token`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: form.toString(),
    });
    if (!resp.ok) {
      await redis.del(`srt:sess:${sid}`);
      return null;
    }
    const tok = (await resp.json()) as { access_token: string; expires_in: number };
    data.accessToken = tok.access_token;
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
    if (!headerCsrf || headerCsrf !== sess.data.csrfToken) {
      void problem(reply, 403, "ERR_CSRF_INVALID", "Missing or invalid CSRF token");
      return null;
    }
  }
  return sess.data;
}

export async function requirePermission(
  reply: FastifyReply,
  sess: SessionData,
  permission: string,
): Promise<boolean> {
  const gate = await downstream(`${URLS.entitlement}/v1/authz/check`, sess, {
    method: "POST",
    body: JSON.stringify({ actorUserId: sess.userId, permission, resource: { type: "CATALOG" } }),
  });
  if (gate.status !== 200 || !gate.body?.allowed) {
    void problem(reply, 403, "ERR_MISSING_PERMISSION", "Access denied", `Missing ${permission}`);
    return false;
  }
  return true;
}
