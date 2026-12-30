/**
 * W3C Trace Context propagation, opt-in OTLP/HTTP JSON tracing, and Prometheus /metrics for bff-web.
 *
 * Uses zero extra npm dependencies; OTLP export stays completely inactive unless
 * OTEL_EXPORTER_OTLP_ENDPOINT (or OTEL_EXPORTER_OTLP_TRACES_ENDPOINT) is set.
 */
import { AsyncLocalStorage } from "node:async_hooks";
import crypto from "node:crypto";
import type { FastifyInstance } from "fastify";

const TRACEPARENT_RE = /^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})(?:-.*)?$/i;
const CORR_ID_RE = /^[A-Za-z0-9._-]{1,128}$/;
const SKIP_SPAN_PATHS = new Set(["/health/live", "/health/ready", "/metrics"]);

function safeCorrelationId(raw?: string | string[]): string {
  const first = Array.isArray(raw) ? raw[0] : raw;
  if (first) {
    const trimmed = first.trim();
    if (CORR_ID_RE.test(trimmed)) return trimmed;
  }
  return crypto.randomUUID();
}

function safeErrorSummary(err: unknown): string {
  if (err instanceof Error) return err.name || "Error";
  return "RequestError";
}
const HISTOGRAM_BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0];

const SERVICE_NAME = process.env.SERVICE_NAME ?? "bff-web";
const ENVIRONMENT = process.env.APP_ENV ?? "local";

export const SPAN_KIND_SERVER = 2;
export const SPAN_KIND_CLIENT = 3;

export interface TraceContext {
  traceId: string;
  spanId: string;
  parentSpanId: string | null;
  flags: string;
  traceparent: string;
  correlationId: string;
  startNs: bigint;
  startPerfMs: number;
}

interface OtlpSpan {
  traceId: string;
  spanId: string;
  parentSpanId?: string;
  name: string;
  kind: number;
  startTimeUnixNano: string;
  endTimeUnixNano: string;
  attributes: Array<{ key: string; value: Record<string, unknown> }>;
  status: { code: number; message?: string };
}

const als = new AsyncLocalStorage<TraceContext>();

const httpRequestsTotal = new Map<string, number>();
const httpDurationSum = new Map<string, number>();
const httpDurationCount = new Map<string, number>();
const httpDurationBuckets = new Map<string, number>();
const otlpExportedTotal = new Map<string, number>();

const spanBuffer: OtlpSpan[] = [];
let flushTimer: NodeJS.Timeout | null = null;
let lastExportWarnMs = 0;

function resolveOtlpTracesUrl(): string | null {
  const explicit = (process.env.OTEL_EXPORTER_OTLP_TRACES_ENDPOINT ?? "").trim();
  if (explicit) return explicit;
  const base = (process.env.OTEL_EXPORTER_OTLP_ENDPOINT ?? "").trim().replace(/\/+$/, "");
  if (!base) return null;
  return base.endsWith("/v1/traces") ? base : `${base}/v1/traces`;
}

const OTLP_TRACES_URL = resolveOtlpTracesUrl();

export function parseTraceparent(header?: string | string[] | null): { traceId: string; spanId: string; flags: string } | null {
  const raw = Array.isArray(header) ? header[0] : header;
  if (!raw) return null;
  const m = TRACEPARENT_RE.exec(raw.trim());
  if (!m) return null;
  const version = m[1].toLowerCase();
  const traceId = m[2].toLowerCase();
  const spanId = m[3].toLowerCase();
  const flags = m[4].toLowerCase();
  if (version === "ff" || traceId === "0".repeat(32) || spanId === "0".repeat(16)) return null;
  return { traceId, spanId, flags };
}

export function parseOrCreateTraceparent(header?: string | string[] | null): Omit<TraceContext, "correlationId" | "startNs" | "startPerfMs"> {
  const parsed = parseTraceparent(header);
  const spanId = crypto.randomBytes(8).toString("hex");
  if (!parsed) {
    const traceId = crypto.randomBytes(16).toString("hex");
    const flags = "01";
    return { traceId, spanId, parentSpanId: null, flags, traceparent: `00-${traceId}-${spanId}-${flags}` };
  }
  return {
    traceId: parsed.traceId,
    spanId,
    parentSpanId: parsed.spanId,
    flags: parsed.flags,
    traceparent: `00-${parsed.traceId}-${spanId}-${parsed.flags}`,
  };
}

export function newChildTraceparent(parent?: string | null): string {
  return parseOrCreateTraceparent(parent).traceparent;
}

export function getCurrentTrace(): TraceContext | undefined {
  return als.getStore();
}

export function getCurrentTraceparent(): string | undefined {
  return als.getStore()?.traceparent;
}

export function getCurrentCorrelationId(): string | undefined {
  return als.getStore()?.correlationId;
}

function nowUnixNano(): bigint {
  return BigInt(Date.now()) * 1_000_000n + (process.hrtime.bigint() % 1_000_000n);
}

function isSampled(flags: string): boolean {
  return (parseInt(flags, 16) & 0x01) === 1;
}

function otlpAttr(key: string, value: unknown): { key: string; value: Record<string, unknown> } {
  if (typeof value === "boolean") return { key, value: { boolValue: value } };
  if (typeof value === "number") {
    return Number.isInteger(value)
      ? { key, value: { intValue: String(value) } }
      : { key, value: { doubleValue: value } };
  }
  return { key, value: { stringValue: String(value) } };
}

function inc(map: Map<string, number>, key: string, delta = 1) {
  map.set(key, (map.get(key) ?? 0) + delta);
}

async function flushSpans(): Promise<void> {
  if (!OTLP_TRACES_URL || spanBuffer.length === 0) return;
  const batch = spanBuffer.splice(0, 64);
  const body = JSON.stringify({
    resourceSpans: [
      {
        resource: {
          attributes: [
            otlpAttr("service.name", SERVICE_NAME),
            otlpAttr("deployment.environment", ENVIRONMENT),
          ],
        },
        scopeSpans: [
          {
            scope: { name: "srt.bff.telemetry", version: "1.0.0" },
            spans: batch,
          },
        ],
      },
    ],
  });
  try {
    const resp = await fetch(OTLP_TRACES_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      signal: AbortSignal.timeout(2500),
    });
    if (resp.ok) {
      inc(otlpExportedTotal, "ok", batch.length);
    } else {
      inc(otlpExportedTotal, "error", batch.length);
    }
  } catch (err) {
    inc(otlpExportedTotal, "error", batch.length);
    const now = Date.now();
    if (now - lastExportWarnMs >= 60_000) {
      lastExportWarnMs = now;
      console.warn(`[telemetry] OTLP export to ${OTLP_TRACES_URL} failed:`, err);
    }
  }
}

export function emitSpan(params: {
  name: string;
  traceId: string;
  spanId: string;
  parentSpanId: string | null;
  flags: string;
  kind: number;
  startNs: bigint;
  endNs: bigint;
  attributes?: Record<string, unknown>;
  error?: boolean;
  errorMessage?: string;
}): void {
  if (!OTLP_TRACES_URL || !isSampled(params.flags)) return;
  if (spanBuffer.length >= 2048) {
    inc(otlpExportedTotal, "dropped", 1);
    return;
  }
  const attrs = Object.entries(params.attributes ?? {})
    .filter(([, v]) => v !== undefined && v !== null)
    .map(([k, v]) => otlpAttr(k, v));
  const span: OtlpSpan = {
    traceId: params.traceId,
    spanId: params.spanId,
    name: params.name,
    kind: params.kind,
    startTimeUnixNano: params.startNs.toString(),
    endTimeUnixNano: (params.endNs >= params.startNs ? params.endNs : params.startNs).toString(),
    attributes: attrs,
    status: params.error
      ? { code: 2, message: (params.errorMessage ?? "").slice(0, 256) }
      : { code: 1 },
  };
  if (params.parentSpanId) span.parentSpanId = params.parentSpanId;
  spanBuffer.push(span);
  if (spanBuffer.length >= 64) {
    void flushSpans();
  }
}

export function startClientSpan(targetUrl: string, method: string): {
  traceparent: string;
  finish: (statusCode: number, err?: unknown) => void;
} {
  const parent = getCurrentTrace();
  const child = parseOrCreateTraceparent(parent?.traceparent);
  const startNs = nowUnixNano();
  let host = "";
  try {
    const parsed = new URL(targetUrl);
    host = parsed.host;
  } catch {
    // keep empty host
  }
  return {
    traceparent: child.traceparent,
    finish(statusCode: number, err?: unknown) {
      emitSpan({
        name: `HTTP ${method.toUpperCase()} ${host}`,
        traceId: child.traceId,
        spanId: child.spanId,
        parentSpanId: child.parentSpanId,
        flags: child.flags,
        kind: SPAN_KIND_CLIENT,
        startNs,
        endNs: nowUnixNano(),
        attributes: {
          "http.request.method": method.toUpperCase(),
          "server.address": host,
          "http.response.status_code": statusCode,
          "srt.correlation_id": parent?.correlationId,
        },
        error: Boolean(err) || statusCode >= 500,
        errorMessage: err ? safeErrorSummary(err) : undefined,
      });
    },
  };
}

function recordHttpRequest(method: string, route: string, statusCode: number, durationS: number) {
  const m = method.toUpperCase();
  const r = route || "UNMATCHED";
  const sc = `${Math.floor(statusCode / 100)}xx`;
  inc(httpRequestsTotal, `${m}\t${r}\t${sc}`);
  inc(httpDurationSum, `${m}\t${r}`, durationS);
  inc(httpDurationCount, `${m}\t${r}`);
  for (const b of HISTOGRAM_BUCKETS) {
    if (durationS <= b) inc(httpDurationBuckets, `${m}\t${r}\t${b}`);
  }
}

function esc(val: string): string {
  return val.replace(/\\/g, "\\\\").replace(/\r/g, "\\r").replace(/\n/g, "\\n").replace(/"/g, '\\"');
}

export function renderPrometheusMetrics(): string {
  const lines = [
    "# HELP srt_service_info Service build/runtime metadata.",
    "# TYPE srt_service_info gauge",
    `srt_service_info{service="${esc(SERVICE_NAME)}",environment="${esc(ENVIRONMENT)}"} 1`,
  ];
  if (httpRequestsTotal.size > 0) {
    lines.push("# HELP srt_http_requests_total Total HTTP requests handled.");
    lines.push("# TYPE srt_http_requests_total counter");
    for (const [k, count] of [...httpRequestsTotal.entries()].sort()) {
      const [method, route, statusClass] = k.split("\t");
      lines.push(
        `srt_http_requests_total{service="${esc(SERVICE_NAME)}",method="${esc(method)}",route="${esc(route)}",status_class="${esc(statusClass)}"} ${count}`,
      );
    }
  }
  if (httpDurationCount.size > 0) {
    lines.push("# HELP srt_http_request_duration_seconds HTTP request latency in seconds.");
    lines.push("# TYPE srt_http_request_duration_seconds histogram");
    for (const [k, count] of [...httpDurationCount.entries()].sort()) {
      const [method, route] = k.split("\t");
      const base = `service="${esc(SERVICE_NAME)}",method="${esc(method)}",route="${esc(route)}"`;
      for (const b of HISTOGRAM_BUCKETS) {
        const bc = httpDurationBuckets.get(`${method}\t${route}\t${b}`) ?? 0;
        lines.push(`srt_http_request_duration_seconds_bucket{${base},le="${b}"} ${bc}`);
      }
      lines.push(`srt_http_request_duration_seconds_bucket{${base},le="+Inf"} ${count}`);
      lines.push(`srt_http_request_duration_seconds_sum{${base}} ${(httpDurationSum.get(k) ?? 0).toFixed(6)}`);
      lines.push(`srt_http_request_duration_seconds_count{${base}} ${count}`);
    }
  }
  if (otlpExportedTotal.size > 0) {
    lines.push("# HELP srt_traces_exported_total OTLP spans exported/failed/dropped.");
    lines.push("# TYPE srt_traces_exported_total counter");
    for (const [outcome, count] of [...otlpExportedTotal.entries()].sort()) {
      lines.push(`srt_traces_exported_total{service="${esc(SERVICE_NAME)}",outcome="${esc(outcome)}"} ${count}`);
    }
  }
  return lines.join("\n") + "\n";
}

export function installBffTelemetry(app: FastifyInstance): void {
  if (OTLP_TRACES_URL && !flushTimer) {
    flushTimer = setInterval(() => {
      void flushSpans();
    }, 2000);
    flushTimer.unref();
  }

  app.addHook("onRequest", (req, reply, done) => {
    const correlationId = safeCorrelationId(req.headers["x-correlation-id"]);
    const tp = parseOrCreateTraceparent(req.headers["traceparent"]);
    const ctx: TraceContext = {
      ...tp,
      correlationId,
      startNs: nowUnixNano(),
      startPerfMs: performance.now(),
    };
    (req as any).__srtTrace = ctx;
    reply.header("X-Correlation-Id", correlationId);
    reply.header("X-Trace-Id", ctx.traceId);
    reply.header("traceparent", ctx.traceparent);
    als.run(ctx, done);
  });

  app.addHook("onResponse", async (req, reply) => {
    const ctx = (req as any).__srtTrace as TraceContext | undefined;
    if (!ctx) return;
    const durationS = (performance.now() - ctx.startPerfMs) / 1000;
    const route = req.routeOptions?.url || "UNMATCHED";
    const statusCode = reply.statusCode;
    const rawPath = (req.url ?? "").split("?")[0];
    recordHttpRequest(req.method, route, statusCode, durationS);
    if (statusCode >= 400 || !SKIP_SPAN_PATHS.has(rawPath)) {
      emitSpan({
        name: `${req.method} ${route}`,
        traceId: ctx.traceId,
        spanId: ctx.spanId,
        parentSpanId: ctx.parentSpanId,
        flags: ctx.flags,
        kind: SPAN_KIND_SERVER,
        startNs: ctx.startNs,
        endNs: nowUnixNano(),
        attributes: {
          "http.request.method": req.method,
          "http.route": route,
          "url.path": route,
          "http.response.status_code": statusCode,
          "srt.correlation_id": ctx.correlationId,
        },
        error: statusCode >= 500,
      });
    }
  });

  app.get("/metrics", async (_req, reply) => {
    return reply.type("text/plain; version=0.0.4; charset=utf-8").send(renderPrometheusMetrics());
  });
}
