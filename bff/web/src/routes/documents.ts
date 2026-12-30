/** Documents, file format policy, document types registry, and upload link management (employee BFF).
 *
 * Unauthenticated external client uploads live in the standalone bff-public-intake service.
 */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { requireSession } from "../lib/session.js";
import { requireSafeSegment } from "../lib/validation.js";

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

  app.patch<{ Querystring: { mimeType?: string } }>("/api/v1/file-formats", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.mimeType !== undefined) qs.set("mimeType", req.query.mimeType);
    const r = await downstream(`${URLS.document}/v1/file-formats?${qs.toString()}`, sess, {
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
    if (!requireSafeSegment(reply, req.params.code, "documentType")) return;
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
    if (!requireSafeSegment(reply, req.params.code, "documentType")) return;
    const r = await downstream(`${URLS.document}/v1/document-types/${encodeURIComponent(req.params.code)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/documents/upload-intent", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.requestId, "requestId")) return;
    const body = { ...(req.body as Record<string, any>), requestId: req.params.requestId };
    const r = await downstream(`${URLS.document}/v1/documents/upload-intent`, sess, {
      method: "POST",
      body: JSON.stringify(body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.get<{
    Querystring: {
      requestId?: string;
      documentType?: string;
      scanStatus?: string;
      verificationStatus?: string;
      legalHold?: string;
      includeDeleted?: string;
      limit?: string;
      offset?: string;
    };
  }>("/api/v1/documents", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(req.query)) {
      if (v !== undefined && v !== "") qs.set(k, v);
    }
    const s = qs.toString();
    const r = await downstream(`${URLS.document}/v1/documents${s ? `?${s}` : ""}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Querystring: { requestId?: string } }>("/api/v1/documents/upload-links", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.requestId) qs.set("requestId", req.query.requestId);
    const s = qs.toString();
    const r = await downstream(`${URLS.document}/v1/documents/upload-links${s ? `?${s}` : ""}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { documentId: string } }>("/api/v1/documents/:documentId", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/versions", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}/versions`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { documentId: string } }>("/api/v1/documents/:documentId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/rescan", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}/rescan`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/complete", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}/complete`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/download-url", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}/download-url`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/legal-hold", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}/legal-hold`, sess, {
      method: "POST",
      body: JSON.stringify(req.body ?? { legalHold: true }),
    });
    return reply.code(r.status).send(r.body);
  });

  app.delete<{ Params: { documentId: string } }>("/api/v1/documents/:documentId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}`, sess, { method: "DELETE" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { documentId: string } }>("/api/v1/documents/:documentId/verify", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.documentId, "documentId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/${encodeURIComponent(req.params.documentId)}/verify`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/upload-links", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.requestId, "requestId")) return;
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
    if (!requireSafeSegment(reply, req.params.linkId, "linkId")) return;
    const r = await downstream(`${URLS.document}/v1/documents/upload-links/${encodeURIComponent(req.params.linkId)}/revoke`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });
}
