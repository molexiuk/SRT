/** Liveness and readiness health check routes. */
import type { FastifyInstance } from "fastify";
import { redis } from "../lib/redis.js";

export async function healthRoutes(app: FastifyInstance): Promise<void> {
  app.get("/health/live", async () => ({ status: "ok", service: "bff-web" }));

  app.get("/health/ready", async (req, reply) => {
    const start = Date.now();
    let redisCheck: { ok: boolean; latencyMs: number; error?: string };
    try {
      const pong = await Promise.race([
        redis.ping(),
        new Promise<string>((_, reject) => setTimeout(() => reject(new Error("Redis ping timed out")), 1500)),
      ]);
      redisCheck = { ok: pong === "PONG", latencyMs: Date.now() - start };
      if (!redisCheck.ok) {
        req.log.warn({ pong }, "Redis health ping returned unexpected reply");
        redisCheck.error = "Redis health check failed";
      }
    } catch (err) {
      req.log.warn({ err }, "Redis health check failed");
      redisCheck = { ok: false, latencyMs: Date.now() - start, error: "Redis unreachable" };
    }
    const ok = redisCheck.ok;
    return reply.code(ok ? 200 : 503).send({
      status: ok ? "ok" : "unhealthy",
      service: "bff-web",
      checks: { redis: redisCheck },
    });
  });
}
