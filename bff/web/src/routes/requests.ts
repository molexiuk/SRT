/** Workbenches, service request workspace composition, lifecycle, and reason codes. */
import crypto from "node:crypto";
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream } from "../lib/http.js";
import { requireSession } from "../lib/session.js";

export async function requestRoutes(app: FastifyInstance): Promise<void> {
  app.get<{ Querystring: Record<string, string> }>("/api/v1/workbenches/requests", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const [reqs, queues] = await Promise.all([
      downstream(`${URLS.request}/v1/requests?${qs.toString()}`, sess),
      downstream(`${URLS.entitlement}/v1/queues`, sess),
    ]);
    if (reqs.status !== 200) return reply.code(reqs.status).send(reqs.body);
    const qMap = new Map<string, any>((queues.body?.items ?? []).map((q: any) => [q.id, q]));
    const enriched = (reqs.body?.items ?? []).map((item: any) => ({
      ...item,
      ownerQueueCode: qMap.get(item.ownerQueueId)?.code ?? item.ownerQueueId,
      ownerQueueName: qMap.get(item.ownerQueueId)?.name ?? "",
    }));
    return reply.send({ items: enriched, nextCursor: reqs.body?.nextCursor ?? null });
  });

  app.post("/api/v1/requests", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const idem = String(req.headers["idempotency-key"] ?? crypto.randomUUID());
    const r = await downstream(`${URLS.request}/v1/requests`, sess, {
      method: "POST",
      headers: { "Idempotency-Key": idem },
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/workspace", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const id = req.params.requestId;
    const reqRes = await downstream(`${URLS.request}/v1/requests/${id}`, sess);
    if (reqRes.status !== 200) return reply.code(reqRes.status).send(reqRes.body);
    const caseData = reqRes.body;

    const [schemaRes, wfRes, docsRes, commentsRes, histRes, queuesRes, linksRes, docTypesRes, formatsRes] = await Promise.all([
      downstream(`${URLS.catalog}/v1/form-schemas/${caseData.formSchemaVersionId}`, sess),
      downstream(`${URLS.workflow}/v1/workflows/by-request/${id}`, sess),
      downstream(`${URLS.document}/v1/documents?requestId=${id}`, sess),
      downstream(`${URLS.request}/v1/requests/${id}/comments`, sess),
      downstream(`${URLS.request}/v1/requests/${id}/assignment-history`, sess),
      downstream(`${URLS.entitlement}/v1/queues`, sess),
      downstream(`${URLS.document}/v1/documents/upload-links?requestId=${id}`, sess),
      downstream(`${URLS.document}/v1/document-types?activeOnly=false`, sess),
      downstream(`${URLS.document}/v1/file-formats?enabledOnly=true`, sess),
    ]);

    if (reqRes.etag) reply.header("ETag", reqRes.etag);
    return reply.send({
      request: caseData,
      pinnedFormSchema: schemaRes.body?.schemaDocument ?? null,
      workflow: wfRes.body ?? null,
      documents: docsRes.body?.items ?? [],
      documentTypes: docTypesRes.body?.items ?? [],
      fileFormats: formatsRes.body?.items ?? [],
      uploadLinks: linksRes.body?.items ?? [],
      comments: commentsRes.body?.items ?? [],
      reassignmentHistory: histRes.body?.items ?? [],
      queues: queuesRes.body?.items ?? [],
    });
  });

  app.patch<{ Params: { requestId: string } }>("/api/v1/requests/:requestId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const ifMatch = String(req.headers["if-match"] ?? '"1"');
    const r = await downstream(`${URLS.request}/v1/requests/${req.params.requestId}`, sess, {
      method: "PATCH",
      headers: { "If-Match": ifMatch },
      body: JSON.stringify(req.body),
    });
    if (r.etag) reply.header("ETag", r.etag);
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/tasks", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.workflow}/v1/workflows/by-request/${req.params.requestId}/tasks`, sess, {
      method: "POST",
      body: JSON.stringify(req.body ?? {}),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/claim", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.request}/v1/requests/${req.params.requestId}/claim`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/reassign", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.request}/v1/requests/${req.params.requestId}/reassign`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/accept-handoff", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.request}/v1/requests/${req.params.requestId}/accept-handoff`, sess, { method: "POST" });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { requestId: string } }>("/api/v1/requests/:requestId/comments", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.request}/v1/requests/${req.params.requestId}/comments`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  // Reassignment Reason Codes (owned by request-service)
  app.get<{ Querystring: { includeInactive?: string } }>("/api/v1/admin/requests/reassignment-reason-codes", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = req.query.includeInactive ? `?includeInactive=${encodeURIComponent(req.query.includeInactive)}` : "";
    const r = await downstream(`${URLS.request}/v1/reassignment-reason-codes${qs}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/requests/reassignment-reason-codes", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.request}/v1/reassignment-reason-codes`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { code: string } }>("/api/v1/admin/requests/reassignment-reason-codes/:code", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.request}/v1/reassignment-reason-codes/${encodeURIComponent(req.params.code)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });
}
