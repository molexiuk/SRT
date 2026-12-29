/**
 * SRT Web BFF (TypeScript / Fastify) — composition root.
 *
 * Keeps one deployable BFF per client UI while delegating routes into
 * domain-aligned Fastify plugins under src/routes/.
 */
import cookie from "@fastify/cookie";
import cors from "@fastify/cors";
import Fastify from "fastify";
import { PORT } from "./config.js";
import { installBffTelemetry } from "./lib/telemetry.js";
import { auditRoutes } from "./routes/audit.js";
import { authRoutes } from "./routes/auth.js";
import { catalogRoutes } from "./routes/catalog.js";
import { customerRoutes } from "./routes/customers.js";
import { documentRoutes } from "./routes/documents.js";
import { healthRoutes } from "./routes/health.js";
import { notificationRoutes } from "./routes/notifications.js";
import { orgRoutes } from "./routes/org.js";
import { productRoutes } from "./routes/products.js";
import { requestRoutes } from "./routes/requests.js";
import { taskRoutes } from "./routes/tasks.js";

const app = Fastify({ logger: true });

installBffTelemetry(app);

await app.register(cookie);
await app.register(cors, { origin: true, credentials: true });

await app.register(healthRoutes);
await app.register(authRoutes);
await app.register(catalogRoutes);
await app.register(requestRoutes);
await app.register(taskRoutes);
await app.register(documentRoutes);
await app.register(customerRoutes);
await app.register(productRoutes);
await app.register(orgRoutes);
await app.register(notificationRoutes);
await app.register(auditRoutes);

await app.listen({ port: PORT, host: "0.0.0.0" });
