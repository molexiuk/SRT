/** Notifications inbox and tenant/user-isolated realtime Redis-backed SSE stream. */
import type { FastifyInstance, FastifyReply } from "fastify";
import { SESSION_COOKIE, URLS } from "../config.js";
import { downstream, problem } from "../lib/http.js";
import { subRedis } from "../lib/redis.js";
import { getSession, requireSession } from "../lib/session.js";
import { isValidSid, requireSafeSegment } from "../lib/validation.js";

const MAX_SSE_PER_USER = Number(process.env.MAX_SSE_PER_USER ?? 5);
const SSE_HEARTBEAT_MS = 25_000;

interface SseClientEntry {
  tenantId: string;
  userId: string;
  sid: string;
  expiresAtMs: number;
  timer: NodeJS.Timeout;
}

const sseClients = new Map<FastifyReply, SseClientEntry>();

export function closeSseForSession(sid: string): void {
  for (const [res, entry] of sseClients) {
    if (entry.sid === sid) {
      clearInterval(entry.timer);
      sseClients.delete(res);
      try {
        if (!res.raw.destroyed) res.raw.end();
      } catch {
        // ignore closed socket
      }
    }
  }
}

function safeSseWrite(res: FastifyReply, chunk: string): boolean {
  try {
    if (res.raw.destroyed || res.raw.writableEnded) return false;
    res.raw.write(chunk);
    return true;
  } catch {
    return false;
  }
}

export async function notificationRoutes(app: FastifyInstance): Promise<void> {
  app.get<{ Querystring: { unreadOnly?: string; limit?: string } }>("/api/v1/notifications", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.unreadOnly !== undefined) qs.set("unreadOnly", req.query.unreadOnly === "true" ? "true" : "false");
    if (req.query.limit !== undefined) {
      const lim = Number(req.query.limit);
      if (Number.isInteger(lim) && lim >= 1 && lim <= 100) qs.set("limit", String(lim));
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const r = await downstream(`${URLS.notification}/v1/notifications${suffix}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/notifications/read-all", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.notification}/v1/notifications/read-all`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { id: string } }>("/api/v1/notifications/:id/read", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.id, "notificationId")) return;
    const r = await downstream(`${URLS.notification}/v1/notifications/${encodeURIComponent(req.params.id)}/read`, sess, {
      method: "POST",
    });
    return reply.code(r.status).send(r.body);
  });

  subRedis.on("error", (err) => {
    app.log.error({ err }, "SSE Redis subscriber error");
  });
  await subRedis.psubscribe("srt:sse:*");
  subRedis.on("pmessage", (_pattern, channel, message) => {
    let parsed: any;
    try {
      parsed = JSON.parse(message);
    } catch {
      return;
    }
    if (typeof parsed?.tenantId !== "string" || !parsed.tenantId) return;
    const now = Date.now();
    for (const [res, entry] of sseClients) {
      if (entry.expiresAtMs <= now) {
        clearInterval(entry.timer);
        sseClients.delete(res);
        try {
          if (!res.raw.destroyed) res.raw.end();
        } catch {
          // ignore
        }
        continue;
      }
      const userChannel = `srt:sse:${entry.tenantId}:u:${entry.userId}`;
      const broadcastChannel = `srt:sse:${entry.tenantId}:all`;
      if ((channel === userChannel || channel === broadcastChannel) && parsed.tenantId === entry.tenantId) {
        if (!safeSseWrite(res, `event: srt\ndata: ${message}\n\n`)) {
          clearInterval(entry.timer);
          sseClients.delete(res);
        }
      }
    }
  });

  app.get("/api/v1/stream", async (req, reply) => {
    const active = await getSession(req);
    if (!active) {
      return problem(reply, 401, "ERR_UNAUTHENTICATED", "Authentication required");
    }
    const { id: sid, data: sess } = active;
    if (!sess.tenantId) {
      return problem(reply, 403, "ERR_TENANT_REQUIRED", "Session is missing tenant context");
    }
    let userCount = 0;
    for (const entry of sseClients.values()) {
      if (entry.tenantId === sess.tenantId && entry.userId === sess.userId) userCount++;
    }
    if (userCount >= MAX_SSE_PER_USER) {
      return problem(reply, 429, "ERR_SSE_LIMIT", "Too many active event streams for this user");
    }

    reply.raw.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
    });
    safeSseWrite(reply, ": connected\n\n");

    const timer = setInterval(() => {
      const currentSid = req.cookies[SESSION_COOKIE];
      const entry = sseClients.get(reply);
      if (!entry || !isValidSid(currentSid) || Date.now() >= entry.expiresAtMs) {
        clearInterval(timer);
        sseClients.delete(reply);
        try {
          if (!reply.raw.destroyed) reply.raw.end();
        } catch {
          // ignore
        }
        return;
      }
      if (!safeSseWrite(reply, ": keepalive\n\n")) {
        clearInterval(timer);
        sseClients.delete(reply);
      }
    }, SSE_HEARTBEAT_MS);
    timer.unref();

    sseClients.set(reply, {
      tenantId: sess.tenantId,
      userId: sess.userId,
      sid,
      expiresAtMs: sess.expiresAtMs,
      timer,
    });
    req.raw.on("close", () => {
      clearInterval(timer);
      sseClients.delete(reply);
    });
  });
}
