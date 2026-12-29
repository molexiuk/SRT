/** Notifications inbox and tenant-filtered realtime Redis-backed SSE stream. */
import type { FastifyInstance, FastifyReply } from "fastify";
import { SSE_CHANNEL, URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { subRedis } from "../lib/redis.js";
import { requireSession } from "../lib/session.js";

const DEFAULT_TENANT_ID = process.env.DEFAULT_TENANT_ID || "00000000-0000-4000-9000-000000000001";

export async function notificationRoutes(app: FastifyInstance): Promise<void> {
  app.get("/api/v1/notifications", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.notification}/v1/notifications`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/notifications/read-all", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.notification}/v1/notifications/read-all`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  const sseClients = new Map<FastifyReply, string>();
  await subRedis.subscribe(SSE_CHANNEL);
  subRedis.on("message", (_channel, message) => {
    let msgTenantId: string | undefined;
    try {
      const parsed = JSON.parse(message);
      if (typeof parsed?.tenantId === "string" && parsed.tenantId.length > 0) {
        msgTenantId = parsed.tenantId;
      }
    } catch {
      return;
    }
    if (!msgTenantId) return;
    for (const [res, clientTenantId] of sseClients) {
      if (clientTenantId === msgTenantId) {
        res.raw.write(`event: srt\ndata: ${message}\n\n`);
      }
    }
  });

  app.get("/api/v1/stream", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    reply.raw.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
    });
    reply.raw.write(": connected\n\n");
    sseClients.set(reply, sess.tenantId || DEFAULT_TENANT_ID);
    req.raw.on("close", () => {
      sseClients.delete(reply);
    });
  });
}
