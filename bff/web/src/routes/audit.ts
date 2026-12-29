/** Immutable compliance audit log and hash-chain integrity verification routes. */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { requireSession } from "../lib/session.js";

export async function auditRoutes(app: FastifyInstance): Promise<void> {
  app.get<{ Querystring: Record<string, string> }>("/api/v1/audit/events", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.audit}/v1/audit/events?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/audit/integrity/verify", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.audit}/v1/audit/integrity/verify`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });
}
