/** Customers (institutions, individuals, contacts, accounts, master-system crosswalks). */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { requireSession } from "../lib/session.js";

export async function customerRoutes(app: FastifyInstance): Promise<void> {
  app.get<{ Querystring: Record<string, string> }>("/api/v1/customers/lookup", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.customer}/v1/customers/lookup?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: Record<string, string> }>("/api/v1/customers/resolve", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.customer}/v1/customers/resolve?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: Record<string, string> }>("/api/v1/customers", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.customer}/v1/customers?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { customerId: string } }>("/api/v1/customers/:customerId", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/customers/${encodeURIComponent(req.params.customerId)}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/customers", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/customers`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { customerId: string } }>("/api/v1/customers/:customerId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/customers/${encodeURIComponent(req.params.customerId)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { customerId: string } }>("/api/v1/customers/:customerId/contacts", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/customers/${encodeURIComponent(req.params.customerId)}/contacts`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { customerId: string } }>("/api/v1/customers/:customerId/external-refs", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/customers/${encodeURIComponent(req.params.customerId)}/external-refs`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { customerId: string } }>("/api/v1/customers/:customerId/hydrate", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/customers/${encodeURIComponent(req.params.customerId)}/hydrate`, sess, {
      method: "POST",
    });
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: Record<string, string> }>("/api/v1/accounts/lookup", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.customer}/v1/accounts/lookup?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: Record<string, string> }>("/api/v1/accounts", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.customer}/v1/accounts?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { accountId: string } }>("/api/v1/accounts/:accountId", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/accounts/${encodeURIComponent(req.params.accountId)}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/accounts", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/accounts`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { accountId: string } }>("/api/v1/accounts/:accountId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/accounts/${encodeURIComponent(req.params.accountId)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { accountId: string } }>("/api/v1/accounts/:accountId/external-refs", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.customer}/v1/accounts/${encodeURIComponent(req.params.accountId)}/external-refs`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });
}
