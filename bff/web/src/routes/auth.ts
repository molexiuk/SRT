/** Authentication, dev persona login, logout, and current-user routes. */
import crypto from "node:crypto";
import type { FastifyInstance } from "fastify";
import {
  APP_ENV,
  AUTH_RATE_LIMIT_MAX,
  AUTH_RATE_LIMIT_WINDOW_SEC,
  COOKIE_SECURE,
  ENABLE_DEV_AUTH,
  SESSION_COOKIE,
  SESSION_TTL_SEC,
  URLS,
} from "../config.js";
import { checkRateLimit, downstream, problem } from "../lib/http.js";
import { redis } from "../lib/redis.js";
import { requireSession, type SessionData } from "../lib/session.js";
import { isSafePathSegment, isValidSid } from "../lib/validation.js";
import { closeSseForSession } from "./notifications.js";

function extractTenantFromJwt(token: string): string | undefined {
  try {
    const parts = token.split(".");
    if (parts.length < 2) return undefined;
    const payload = JSON.parse(Buffer.from(parts[1], "base64url").toString("utf8"));
    return typeof payload?.srt_tenant_id === "string" ? payload.srt_tenant_id : undefined;
  } catch {
    return undefined;
  }
}

export async function authRoutes(app: FastifyInstance): Promise<void> {
  if (APP_ENV === "local" && ENABLE_DEV_AUTH) {
    app.get("/api/v1/auth/dev-personas", async (_req, reply) => {
      const r = await downstream(`${URLS.identity}/dev/personas`, null);
      return reply.code(r.status).send(r.body);
    });

    app.post("/api/v1/auth/dev-persona", async (req, reply) => {
      const rl = await checkRateLimit(
        `srt:rl:auth:dev-persona:${req.ip}`,
        AUTH_RATE_LIMIT_MAX,
        AUTH_RATE_LIMIT_WINDOW_SEC,
      );
      if (!rl.allowed) {
        reply.header("Retry-After", String(rl.retryAfterSec));
        return problem(reply, 429, "ERR_RATE_LIMITED", "Too many authentication requests");
      }
      const rawBody = req.body as { personaId?: unknown } | null | undefined;
      const personaId = rawBody?.personaId;
      if (!isSafePathSegment(personaId)) {
        return problem(reply, 400, "ERR_INVALID_PERSONA", "Invalid personaId");
      }
      const r = await downstream(`${URLS.identity}/dev/personas/login`, null, {
        method: "POST",
        body: JSON.stringify({ personaId }),
      });
      if (r.status !== 200) return reply.code(r.status).send(r.body);

      const oldSid = req.cookies[SESSION_COOKIE];
      if (isValidSid(oldSid)) {
        closeSseForSession(oldSid);
        await redis.del(`srt:sess:${oldSid}`);
      }

      const sid = crypto.randomBytes(24).toString("base64url");
      const csrf = crypto.randomBytes(24).toString("base64url");
      const sess: SessionData = {
        userId: r.body.persona.srt_user_id,
        tenantId: r.body.persona.tenant_id ?? extractTenantFromJwt(r.body.access_token),
        accessToken: r.body.access_token,
        refreshToken: r.body.refresh_token,
        expiresAtMs: Date.now() + r.body.expires_in * 1000,
        csrfToken: csrf,
      };
      await redis.set(`srt:sess:${sid}`, JSON.stringify(sess), "EX", SESSION_TTL_SEC);

      const prof = await downstream(`${URLS.entitlement}/v1/users/${encodeURIComponent(sess.userId)}/profile`, sess);
      if (prof.status !== 200) {
        await redis.del(`srt:sess:${sid}`);
        return reply.code(prof.status).send(prof.body);
      }
      reply.setCookie(SESSION_COOKIE, sid, {
        httpOnly: true,
        secure: COOKIE_SECURE,
        sameSite: "strict",
        path: "/",
        maxAge: SESSION_TTL_SEC,
      });
      return reply.send({ ...prof.body, csrfToken: csrf });
    });
  }

  app.post("/api/v1/auth/logout", async (req, reply) => {
    const rl = await checkRateLimit(
      `srt:rl:auth:logout:${req.ip}`,
      AUTH_RATE_LIMIT_MAX,
      AUTH_RATE_LIMIT_WINDOW_SEC,
    );
    if (!rl.allowed) {
      reply.header("Retry-After", String(rl.retryAfterSec));
      return problem(reply, 429, "ERR_RATE_LIMITED", "Too many logout requests");
    }
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const sid = req.cookies[SESSION_COOKIE];
    if (isValidSid(sid)) {
      closeSseForSession(sid);
      await redis.del(`srt:sess:${sid}`);
    }
    reply.clearCookie(SESSION_COOKIE, {
      httpOnly: true,
      secure: COOKIE_SECURE,
      sameSite: "strict",
      path: "/",
    });
    return reply.code(204).send();
  });

  app.get("/api/v1/auth/me", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const prof = await downstream(`${URLS.entitlement}/v1/users/${encodeURIComponent(sess.userId)}/profile`, sess);
    if (prof.status !== 200) return reply.code(prof.status).send(prof.body);
    return reply.send({ ...prof.body, csrfToken: sess.csrfToken });
  });
}
