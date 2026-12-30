/** Catalog, intake bundles, federated lookups, forms, workflows, routing, SLA, and calendars. */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream, problem } from "../lib/http.js";
import { requireSession } from "../lib/session.js";
import { isSafePathSegment, requireSafeSegment } from "../lib/validation.js";

export async function catalogRoutes(app: FastifyInstance): Promise<void> {
  app.get("/api/v1/catalog/request-types", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/request-types`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { code: string } }>("/api/v1/catalog/request-types/:code/intake-bundle", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.code, "requestTypeCode")) return;
    const rt = await downstream(`${URLS.catalog}/v1/request-types/${encodeURIComponent(req.params.code)}`, sess);
    if (rt.status !== 200) return reply.code(rt.status).send(rt.body);
    if (!isSafePathSegment(rt.body?.activeFormVersionId)) {
      return problem(reply, 502, "ERR_UPSTREAM_INVALID", "Invalid active form version");
    }
    const [schema, legalEntities] = await Promise.all([
      downstream(`${URLS.catalog}/v1/form-schemas/${encodeURIComponent(rt.body.activeFormVersionId)}`, sess),
      downstream(`${URLS.catalog}/v1/lookups/legal_entities`, sess),
    ]);
    return reply.send({
      requestType: rt.body,
      formSchemaVersionId: rt.body.activeFormVersionId,
      formSchema: schema.body?.schemaDocument,
      defaultLegalEntities: (legalEntities.body?.items ?? []).map((x: any) => ({ id: x.value, name: x.label })),
      allowedPriorities: ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
    });
  });

  app.get<{ Params: { sourceKey: string }; Querystring: { q?: string; customerCode?: string; limit?: string } }>(
    "/api/v1/catalog/lookups/:sourceKey",
    async (req, reply) => {
      const sess = await requireSession(req, reply);
      if (!sess) return;
      if (!requireSafeSegment(reply, req.params.sourceKey, "sourceKey")) return;
      const qs = new URLSearchParams();
      if (req.query.q) qs.set("q", req.query.q);
      if (req.query.customerCode) qs.set("customerCode", req.query.customerCode);
      if (req.query.limit) qs.set("limit", req.query.limit);
      const r = await downstream(`${URLS.catalog}/v1/lookups/${encodeURIComponent(req.params.sourceKey)}?${qs.toString()}`, sess);
      return reply.code(r.status).send(r.body);
    },
  );

  // Catalog Admin — Request Types
  app.get<{ Querystring: { assetClass?: string; activeOnly?: string } }>("/api/v1/admin/catalog/request-types", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    qs.set("activeOnly", req.query.activeOnly ?? "false");
    if (req.query.assetClass) qs.set("assetClass", req.query.assetClass);
    const r = await downstream(`${URLS.catalog}/v1/request-types?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/catalog/request-types", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/request-types`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { code: string } }>("/api/v1/admin/catalog/request-types/:code", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/request-types/${encodeURIComponent(req.params.code)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { code: string } }>("/api/v1/admin/catalog/request-types/:code/activate-version", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/request-types/${encodeURIComponent(req.params.code)}/activate-version`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  // Form Schemas
  app.get<{ Querystring: { requestTypeCode: string } }>("/api/v1/admin/catalog/form-schemas", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams({ requestTypeCode: req.query.requestTypeCode ?? "" });
    const r = await downstream(`${URLS.catalog}/v1/form-schemas?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { versionId: string } }>("/api/v1/admin/catalog/form-schemas/:versionId", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/form-schemas/${encodeURIComponent(req.params.versionId)}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/catalog/form-schemas", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/form-schemas`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.put<{ Params: { versionId: string } }>("/api/v1/admin/catalog/form-schemas/:versionId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/form-schemas/${encodeURIComponent(req.params.versionId)}`, sess, {
      method: "PUT",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { versionId: string } }>("/api/v1/admin/catalog/form-schemas/:versionId/publish", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/form-schemas/${encodeURIComponent(req.params.versionId)}/publish`, sess, {
      method: "POST",
      body: JSON.stringify(req.body ?? { activate: true }),
    });
    return reply.code(r.status).send(r.body);
  });

  // Workflow Templates
  app.get<{ Querystring: { requestTypeCode: string } }>("/api/v1/admin/catalog/workflow-templates", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams({ requestTypeCode: req.query.requestTypeCode ?? "" });
    const r = await downstream(`${URLS.catalog}/v1/workflow-templates?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.get<{ Params: { versionId: string } }>("/api/v1/admin/catalog/workflow-templates/:versionId", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/workflow-templates/${encodeURIComponent(req.params.versionId)}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/catalog/workflow-templates", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/workflow-templates`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.put<{ Params: { versionId: string } }>("/api/v1/admin/catalog/workflow-templates/:versionId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/workflow-templates/${encodeURIComponent(req.params.versionId)}`, sess, {
      method: "PUT",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { versionId: string } }>("/api/v1/admin/catalog/workflow-templates/:versionId/publish", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/workflow-templates/${encodeURIComponent(req.params.versionId)}/publish`, sess, {
      method: "POST",
      body: JSON.stringify(req.body ?? { activate: true }),
    });
    return reply.code(r.status).send(r.body);
  });

  // Routing & SLA Policies
  app.get<{ Querystring: { requestTypeCode?: string } }>("/api/v1/admin/catalog/routing-rules", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams();
    if (req.query.requestTypeCode) qs.set("requestTypeCode", req.query.requestTypeCode);
    const r = await downstream(`${URLS.catalog}/v1/routing-rules?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.put("/api/v1/admin/catalog/routing-rules", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/routing-rules`, sess, {
      method: "PUT",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/catalog/routing/evaluate", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/routing/evaluate`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.get("/api/v1/admin/catalog/sla-policies", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/sla-policies`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/catalog/sla-policies", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/sla-policies`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.put<{ Params: { policyId: string } }>("/api/v1/admin/catalog/sla-policies/:policyId", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/sla-policies/${encodeURIComponent(req.params.policyId)}`, sess, {
      method: "PUT",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  // Business Calendars & Holidays
  app.get<{ Querystring: { includeInactive?: string } }>("/api/v1/admin/catalog/business-calendars", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = req.query.includeInactive ? `?includeInactive=${encodeURIComponent(req.query.includeInactive)}` : "";
    const r = await downstream(`${URLS.catalog}/v1/business-calendars${qs}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post("/api/v1/admin/catalog/business-calendars", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/business-calendars`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.patch<{ Params: { code: string } }>("/api/v1/admin/catalog/business-calendars/:code", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/business-calendars/${encodeURIComponent(req.params.code)}`, sess, {
      method: "PATCH",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { code: string } }>("/api/v1/admin/catalog/business-calendars/:code/holidays", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    const r = await downstream(`${URLS.catalog}/v1/business-calendars/${encodeURIComponent(req.params.code)}/holidays`, sess, {
      method: "POST",
      body: JSON.stringify(req.body),
    });
    return reply.code(r.status).send(r.body);
  });

  app.delete<{ Params: { code: string; holidayId: string } }>(
    "/api/v1/admin/catalog/business-calendars/:code/holidays/:holidayId",
    async (req, reply) => {
      const sess = await requireSession(req, reply, true);
      if (!sess) return;
      const r = await downstream(
        `${URLS.catalog}/v1/business-calendars/${encodeURIComponent(req.params.code)}/holidays/${encodeURIComponent(req.params.holidayId)}`,
        sess,
        { method: "DELETE" },
      );
      return reply.code(r.status).send(r.body);
    },
  );
}
