/** Documents, file format policy, document types registry, upload links, and public uploads. */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { checkPublicUploadRateLimit, downstream } from "../lib/http.js";
import { requireSession } from "../lib/session.js";

export async function documentRoutes(app: FastifyInstance): Promise<void> {
  app.get<{ Querystring: { enabledOnly?: string } }>("/api/v1/file-formats", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.enabledOnly !== undefined) qs.set("enabledOnly", req.query.enabledOnly);
    const r = await downstream(`${URLS.document}/v1/file-formats?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/file-formats", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/file-formats`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { "*": string } }>("/api/v1/file-formats/*", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const mime = req.params["*"];
    const r = await downstream(`${URLS.document}/v1/file-formats/${mime}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: { activeOnly?: string; category?: string; q?: string } }>("/api/v1/document-types", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.activeOnly !== undefined) qs.set("activeOnly", req.query.activeOnly);
    if (req.query.category) qs.set("category", req.query.category);
    if (req.query.q) qs.set("q", req.query.q);
    const r = await downstream(`${URLS.document}/v1/document-types?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { code: string } }>("/api/v1/document-types/:code", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/document-types/${encodeURIComponent(req.params.code)}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/document-types", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/document-types`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { code: string } }>("/api/v1/document-types/:code", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/document-types/${encodeURIComponent(req.params.code)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/documents/upload-intent", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const body = { ...(req.body as Record<string, any>), requestId: req.params.requestId };
    const r = await downstream(`${URLS.document}/v1/documents/upload-intent`, sess, {
      method: "POST",
      body: JSON.stringify(body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/complete", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/documents/${req.params.documentId}/complete`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/download-url", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/documents/${req.params.documentId}/download-url`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/legal-hold", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/documents/${req.params.documentId}/legal-hold`, sess, {
      method: "POST",
      body: JSON.stringify(req.body ?? { legalHold: true }),
    });
    return reply.code(r.status).send(r.body);
  });

  app.delete<{ Params: { documentId: string } }>("/api/v1/documents/:documentId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/documents/${req.params.documentId}`, sess, { method: "DELETE" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/verify", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/documents/${req.params.documentId}/verify`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/upload-links", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const body = { ...(req.body as Record<string, any>), requestId: req.params.requestId };
    const r = await downstream(`${URLS.document}/v1/documents/upload-links`, sess, {
      method: "POST",
      body: JSON.stringify(body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { linkId: string } }>("/api/v1/upload-links/:linkId/revoke", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.document}/v1/documents/upload-links/${req.params.linkId}/revoke`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  // Public capability-token endpoints (no session cookie / no CSRF — rate limited)
  app.get<{ Params: { token: string } }>("/api/v1/public-upload/:token", async (req, reply) => {
    if (!(await checkPublicUploadRateLimit(req, reply))) return;
    const r = await downstream(`${URLS.document}/v1/public-upload/${encodeURIComponent(req.params.token)}`, null);
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { token: string } }>("/api/v1/public-upload/:token/intent", async (req, reply) => {
    if (!(await checkPublicUploadRateLimit(req, reply))) return;
    const r = await downstream(`${URLS.document}/v1/public-upload/${encodeURIComponent(req.params.token)}/intent`, null, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { token: string } }>("/api/v1/public-upload/:token/complete", async (req, reply) => {
    if (!(await checkPublicUploadRateLimit(req, reply))) return;
    const r = await downstream(`${URLS.document}/v1/public-upload/${encodeURIComponent(req.params.token)}/complete`, null, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });
}
