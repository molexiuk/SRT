/**
 * SRT Public Intake BFF — isolated, zero-runtime-dependency proxy for one-time client upload links.
 *
 * Explicit boundary guarantees:
 * - Zero third-party runtime npm packages (uses Node.js 22 built-in node:http, node:crypto, fetch).
 * - Zero cookies, zero CSRF sessions, zero Redis session store, zero access to employee services.
 * - Only communicates with document-service /v1/public-upload* using X-Upload-Token header.
 * - Edge rate limiting (limit_req / limit_conn) is enforced at the API Gateway (Nginx/Envoy).
 */
import crypto from "node:crypto";
import http, { type IncomingMessage, type ServerResponse } from "node:http";

const PORT = Number(process.env.PORT ?? 8090);
const DOCUMENT_URL = (process.env.DOCUMENT_URL ?? "http://document-service:8106").replace(/\/$/, "");
const MAX_BODY_BYTES = Number(process.env.MAX_BODY_BYTES ?? 64 * 1024);
const DOWNSTREAM_TIMEOUT_MS = Number(process.env.DOWNSTREAM_TIMEOUT_MS ?? 10_000);
const DOWNSTREAM_MAX_BYTES = Number(process.env.DOWNSTREAM_MAX_BYTES ?? 1024 * 1024);
const CORR_ID_RE = /^[A-Za-z0-9._-]{1,128}$/;

interface RouteSpec {
  method: "GET" | "POST";
  upstreamPath: string;
}

const PROXY_ROUTES = new Map<string, RouteSpec>([
  ["/api/v1/public-upload", { method: "GET", upstreamPath: "/v1/public-upload" }],
  ["/api/v1/public-upload/intent", { method: "POST", upstreamPath: "/v1/public-upload/intent" }],
  ["/api/v1/public-upload/complete", { method: "POST", upstreamPath: "/v1/public-upload/complete" }],
]);

function logJson(level: "info" | "warn" | "error", fields: Record<string, unknown>): void {
  const line = JSON.stringify({ level, ts: new Date().toISOString(), service: "bff-public-intake", ...fields });
  if (level === "error") process.stderr.write(`${line}\n`);
  else process.stdout.write(`${line}\n`);
}

function safeCorrId(req: IncomingMessage): string {
  const raw = req.headers["x-correlation-id"];
  const val = Array.isArray(raw) ? raw[0] : raw;
  if (val && CORR_ID_RE.test(val.trim())) return val.trim();
  return crypto.randomUUID();
}

function sendJson(
  res: ServerResponse,
  status: number,
  payload: string,
  contentType: string,
  corrId?: string,
): void {
  if (res.writableEnded || res.destroyed) return;
  const headers: Record<string, string | number> = {
    "Content-Type": contentType,
    "Content-Length": Buffer.byteLength(payload),
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
  };
  if (corrId) headers["X-Correlation-Id"] = corrId;
  res.writeHead(status, headers);
  res.end(payload);
}

function sendProblem(
  res: ServerResponse,
  status: number,
  code: string,
  title: string,
  corrId: string,
): void {
  const body = JSON.stringify({
    type: `https://srt.bank.example/errors/${code}`,
    title,
    status,
    detail: "",
    code,
    correlationId: corrId,
  });
  sendJson(res, status, body, "application/problem+json; charset=utf-8", corrId);
}

async function readBoundedBody(req: IncomingMessage): Promise<string> {
  return await new Promise<string>((resolve, reject) => {
    const chunks: Buffer[] = [];
    let total = 0;
    let failed = false;

    req.on("data", (chunk: Buffer) => {
      if (failed) return;
      total += chunk.length;
      if (total > MAX_BODY_BYTES) {
        failed = true;
        reject(new Error("BODY_TOO_LARGE"));
        req.resume();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      if (!failed) resolve(Buffer.concat(chunks).toString("utf8"));
    });
    req.on("error", (err) => {
      if (!failed) {
        failed = true;
        reject(err);
      }
    });
  });
}

async function readBoundedUpstream(resp: Response): Promise<string> {
  const declared = Number(resp.headers.get("content-length") ?? "0");
  if (Number.isFinite(declared) && declared > DOWNSTREAM_MAX_BYTES) {
    throw new Error("UPSTREAM_TOO_LARGE");
  }
  if (!resp.body) return "";
  const reader = resp.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > DOWNSTREAM_MAX_BYTES) {
      await reader.cancel();
      throw new Error("UPSTREAM_TOO_LARGE");
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks).toString("utf8");
}

async function handleProxy(
  req: IncomingMessage,
  res: ServerResponse,
  pathname: string,
  spec: RouteSpec,
  corrId: string,
): Promise<number> {
  const rawTok = req.headers["x-upload-token"];
  const token = Array.isArray(rawTok) ? rawTok[0] : rawTok;
  if (!token) {
    sendProblem(res, 400, "ERR_UPLOAD_TOKEN_REQUIRED", "Missing X-Upload-Token header", corrId);
    return 400;
  }

  let bodyToSend: string | undefined;
  if (spec.method === "POST") {
    let rawBody: string;
    try {
      rawBody = await readBoundedBody(req);
    } catch (err) {
      if (err instanceof Error && err.message === "BODY_TOO_LARGE") {
        sendProblem(res, 413, "ERR_PAYLOAD_TOO_LARGE", "Request body exceeds 64 KB limit", corrId);
        return 413;
      }
      sendProblem(res, 400, "ERR_INVALID_BODY", "Failed to read request body", corrId);
      return 400;
    }
    if (rawBody.trim().length > 0) {
      try {
        JSON.parse(rawBody);
      } catch {
        sendProblem(res, 400, "ERR_INVALID_JSON", "Request body must be valid JSON", corrId);
        return 400;
      }
      bodyToSend = rawBody;
    } else {
      bodyToSend = "{}";
    }
  }

  const headers: Record<string, string> = {
    "X-Upload-Token": token,
    "X-Correlation-Id": corrId,
  };
  const tp = req.headers["traceparent"];
  if (typeof tp === "string" && tp.length <= 128) headers["traceparent"] = tp;
  if (spec.method === "POST") headers["Content-Type"] = "application/json";

  let resp: Response;
  try {
    resp = await fetch(`${DOCUMENT_URL}${spec.upstreamPath}`, {
      method: spec.method,
      headers,
      body: bodyToSend,
      signal: AbortSignal.timeout(DOWNSTREAM_TIMEOUT_MS),
    });
  } catch (err) {
    logJson("warn", {
      msg: "document-service request failed",
      route: pathname,
      corrId,
      errName: err instanceof Error ? err.name : "Error",
    });
    sendProblem(res, 503, "ERR_UPSTREAM_UNAVAILABLE", "Upload service unavailable", corrId);
    return 503;
  }

  let text: string;
  try {
    text = await readBoundedUpstream(resp);
  } catch {
    sendProblem(res, 502, "ERR_UPSTREAM_INVALID", "Upstream response exceeded size cap", corrId);
    return 502;
  }

  const upstreamCt = resp.headers.get("content-type") ?? "";
  const isJson = upstreamCt.includes("json");
  if (text.length === 0) {
    sendJson(res, resp.status, "null", "application/json; charset=utf-8", corrId);
  } else if (isJson) {
    sendJson(res, resp.status, text, upstreamCt, corrId);
  } else {
    sendJson(res, resp.status, JSON.stringify({ detail: text }), "application/json; charset=utf-8", corrId);
  }
  return resp.status;
}

const server = http.createServer((req, res) => {
  const corrId = safeCorrId(req);
  void (async () => {
    const method = (req.method ?? "GET").toUpperCase();
    let pathname = "UNMATCHED";
    try {
      pathname = new URL(req.url ?? "/", "http://localhost").pathname;
    } catch {
      sendProblem(res, 400, "ERR_INVALID_URL", "Invalid request URL", corrId);
      return;
    }

    if (method === "GET" && (pathname === "/health/live" || pathname === "/health/ready")) {
      sendJson(res, 200, JSON.stringify({ status: "ok", service: "bff-public-intake" }), "application/json; charset=utf-8");
      return;
    }

    const spec = PROXY_ROUTES.get(pathname);
    if (!spec || spec.method !== method) {
      sendProblem(res, 404, "ERR_NOT_FOUND", "Route not found", corrId);
      logJson("info", { method, route: "UNMATCHED", status: 404, corrId });
      return;
    }

    const status = await handleProxy(req, res, pathname, spec, corrId);
    logJson("info", { method, route: pathname, status, corrId });
  })().catch((err) => {
    logJson("error", { msg: "unhandled error", corrId, errName: err instanceof Error ? err.name : "Error" });
    sendProblem(res, 500, "ERR_INTERNAL", "Internal server error", corrId);
  });
});

server.headersTimeout = 10_000;
server.requestTimeout = 15_000;
server.keepAliveTimeout = 5_000;

for (const sig of ["SIGINT", "SIGTERM"] as const) {
  process.on(sig, () => {
    server.close(() => process.exit(0));
  });
}

server.listen(PORT, "0.0.0.0", () => {
  logJson("info", { msg: "listening", port: PORT });
});
