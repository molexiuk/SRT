/** Asset classes and CIB/Capital Markets product taxonomy routes. */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { requireSession } from "../lib/session.js";

export async function productRoutes(app: FastifyInstance): Promise<void> {
  app.get("/api/v1/asset-classes", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.product}/v1/asset-classes`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: Record<string, string> }>("/api/v1/products", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.product}/v1/products?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { productId: string } }>("/api/v1/products/:productId", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.product}/v1/products/${encodeURIComponent(req.params.productId)}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/products", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.product}/v1/products`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { productId: string } }>("/api/v1/products/:productId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.product}/v1/products/${encodeURIComponent(req.params.productId)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });
}
