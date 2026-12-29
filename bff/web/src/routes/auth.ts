/** Authentication, dev persona login, logout, and current-user routes. */
import crypto from "node:crypto";
import type { FastifyInstance } from "fastify";
import { COOKIE_SECURE, SESSION_COOKIE, SESSION_TTL_SEC, URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { redis } from "../lib/redis.js";
import { requireSession, type SessionData } from "../lib/session.js";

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
  app.get("/api/v1/auth/dev-personas", async (_req, reply) => {
    const r = await downstream(`${URLS.identity}/dev/personas`, null);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/auth/dev-persona", async (req, reply) => {
    const body = req.body as { personaId: string };
    const r = await downstream(`${URLS.identity}/dev/personas/login`, null, {
      method: "POST",
      body: JSON.stringify({ personaId: body.personaId }),
    });
    if (r.status !== 200) return reply.code(r.status).send(r.body);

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
    reply.setCookie(SESSION_COOKIE, sid, {
      httpOnly: true,
      secure: COOKIE_SECURE,
      sameSite: "strict",
      path: "/",
      maxAge: SESSION_TTL_SEC,
    });

    const prof = await downstream(`${URLS.entitlement}/v1/users/${sess.userId}/profile`, sess);
    return reply.send({ ...(prof.body ?? {}), csrfToken: csrf });
  });

  app.post("/api/v1/auth/logout", async (req, reply) => {
    const sid = req.cookies[SESSION_COOKIE];
    if (sid) await redis.del(`srt:sess:${sid}`);
    reply.clearCookie(SESSION_COOKIE, { path: "/" });
    return reply.code(204).send();
  });

  app.get("/api/v1/auth/me", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const prof = await downstream(`${URLS.entitlement}/v1/users/${sess.userId}/profile`, sess);
    if (prof.status !== 200) return reply.code(prof.status).send(prof.body);
    return reply.send({ ...prof.body, csrfToken: sess.csrfToken });
  });
}
