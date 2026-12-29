/** Liveness and readiness health check routes. */
import type { FastifyInstance } from "fastify";
import { redis } from "../lib/redis.js";

export async function healthRoutes(app: FastifyInstance): Promise<void> {
  app.get("/health/live", async () => ({ status: "ok", service: "bff-web" }));

  app.get("/health/ready", async (_req, reply) => {
    const start = Date.now();
    let redisCheck: { ok: boolean; latencyMs: number; error?: string };
    try {
      const pong = await Promise.race([
        redis.ping(),
        new Promise<string>((_, reject) => setTimeout(() => reject(new Error("Redis ping timed out")), 1500)),
      ]);
      redisCheck = { ok: pong === "PONG", latencyMs: Date.now() - start };
      if (!redisCheck.ok) redisCheck.error = `Unexpected PING reply: ${pong}`;
    } catch (err: any) {
      redisCheck = { ok: false, latencyMs: Date.now() - start, error: err?.message || "Redis unreachable" };
    }
    const ok = redisCheck.ok;
    return reply.code(ok ? 200 : 503).send({
      status: ok ? "ok" : "unhealthy",
      service: "bff-web",
      checks: { redis: redisCheck },
    });
  });
}
