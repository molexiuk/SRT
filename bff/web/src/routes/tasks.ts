/** Tasks and four-eyes approval action routes. */
import type { FastifyInstance } from "fastify";
import { URLS } from "../config.js";
import { downstream, problem } from "../lib/http.js";
import { requireSession } from "../lib/session.js";
import { requireSafeSegment } from "../lib/validation.js";

const ALLOWED_TASK_ACTIONS = new Set(["claim", "complete", "approve", "reject", "reassign"]);

export async function taskRoutes(app: FastifyInstance): Promise<void> {
  app.get<{ Querystring: Record<string, string> }>("/api/v1/tasks/my-queue", async (req, reply) => {
    const sess = await requireSession(req, reply);
    if (!sess) return;
    const qs = new URLSearchParams(req.query);
    const r = await downstream(`${URLS.workflow}/v1/tasks?${qs.toString()}`, sess);
    return reply.code(r.status).send(r.body);
  });

  app.post<{ Params: { taskId: string; action: string } }>("/api/v1/tasks/:taskId/actions/:action", async (req, reply) => {
    const sess = await requireSession(req, reply, true);
    if (!sess) return;
    if (!requireSafeSegment(reply, req.params.taskId, "taskId")) return;
    if (!ALLOWED_TASK_ACTIONS.has(req.params.action)) {
      return problem(reply, 400, "ERR_INVALID_ACTION", "Unsupported task action");
    }
    const r = await downstream(`${URLS.workflow}/v1/tasks/${encodeURIComponent(req.params.taskId)}/${req.params.action}`, sess, {
      method: "POST",
      body: JSON.stringify(req.body ?? {}),
    });
    return reply.code(r.status).send(r.body);
  });
}
