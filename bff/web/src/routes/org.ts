/** Org hierarchy, teams, queues, grants, users, roles, barriers, delegations, and access tester. */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { requireSession } from "../lib/session.js";

export async function orgRoutes(app: FastifyInstance): Promise<void> {
  app.get<{ Querystring: { search?: string; includeInactive?: string } }>("/api/v1/admin/org/queues", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.search) qs.set("search", req.query.search);
    if (req.query.includeInactive) qs.set("includeInactive", req.query.includeInactive);
    const s = qs.toString();
    const r = await downstream(`${URLS.entitlement}/v1/queues${s ? `?${s}` : ""}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/queues", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/queues`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { id: string } }>("/api/v1/admin/org/queues/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/queues/${encodeURIComponent(req.params.id)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: { includeInactive?: string } }>("/api/v1/admin/org/org-units", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = req.query.includeInactive ? `?includeInactive=${encodeURIComponent(req.query.includeInactive)}` : "";
    const r = await downstream(`${URLS.entitlement}/v1/org-units${qs}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/org-units", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/org-units`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { id: string } }>("/api/v1/admin/org/org-units/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/org-units/${encodeURIComponent(req.params.id)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/org/teams", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/teams`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/teams", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/teams`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { id: string } }>("/api/v1/admin/org/teams/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/teams/${encodeURIComponent(req.params.id)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { teamId: string } }>("/api/v1/admin/org/teams/:teamId/members", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/teams/${encodeURIComponent(req.params.teamId)}/members`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.delete<{ Params: { teamId: string; userId: string } }>("/api/v1/admin/org/teams/:teamId/members/:userId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(
      `${URLS.entitlement}/v1/teams/${encodeURIComponent(req.params.teamId)}/members/${encodeURIComponent(req.params.userId)}`,
      sess,
      { method: "DELETE" },
    );
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/org/queue-grants", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/queue-grants`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/queue-grants", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/queue-grants`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.delete<{ Params: { id: string } }>("/api/v1/admin/org/queue-grants/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/queue-grants/${encodeURIComponent(req.params.id)}`, sess, { method: "DELETE" });
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/org/users", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/users`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/users", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/users`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { id: string } }>("/api/v1/admin/org/users/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/users/${encodeURIComponent(req.params.id)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { id: string } }>("/api/v1/admin/org/users/:id/profile", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/users/${encodeURIComponent(req.params.id)}/profile`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/authz/check", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/authz/check`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/org/roles", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/roles`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/roles", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/roles`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { id: string } }>("/api/v1/admin/org/roles/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/roles/${encodeURIComponent(req.params.id)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.delete<{ Params: { id: string } }>("/api/v1/admin/org/roles/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/roles/${encodeURIComponent(req.params.id)}`, sess, { method: "DELETE" });
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/org/role-assignments", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/role-assignments`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/role-assignments", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/role-assignments`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.delete<{ Params: { id: string } }>("/api/v1/admin/org/role-assignments/:id", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/role-assignments/${encodeURIComponent(req.params.id)}`, sess, { method: "DELETE" });
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/org/delegations", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/delegations`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/delegations", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/delegations`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { id: string } }>("/api/v1/admin/org/delegations/:id/revoke", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/delegations/${encodeURIComponent(req.params.id)}/revoke`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/org/barrier-clearances", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/barrier-clearances`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/org/barrier-clearances", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/barrier-clearances`, sess, { method: "POST", body: JSON.stringify(req.body) });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { id: string } }>("/api/v1/admin/org/barrier-clearances/:id/revoke", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.entitlement}/v1/barrier-clearances/${encodeURIComponent(req.params.id)}/revoke`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: { q?: string; limit?: string } }>("/api/v1/admin/org/sensitivity-tiers/lookup", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.q) qs.set("q", req.query.q);
    if (req.query.limit) qs.set("limit", req.query.limit);
    const s = qs.toString();
    const r = await downstream(`${URLS.entitlement}/v1/sensitivity-tiers/lookup${s ? `?${s}` : ""}`, sess);
    return reply.code(r.status).send(r.body);
  });
}
