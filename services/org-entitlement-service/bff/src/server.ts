/**
 * SRT Org & Entitlement Admin BFF — zero-runtime-dependency companion backend for the
 * standalone org-entitlement-service administration console.
 *
 * Explicit boundary guarantees:
 * - Zero third-party runtime npm packages (uses Node.js 22 built-in node:http, node:crypto, fetch).
 * - Only communicates with identity-auth-service and org-entitlement-service (zero access to
 *   request, catalog, document, workflow, customer, product, notification, audit, Postgres, or RabbitMQ).
 * - Opaque HttpOnly; SameSite=Strict session cookie + synchronizer X-CSRF-Token header.
 * - Confidential client refresh & revocation via HTTP Basic auth to identity-auth-service.
 * - Single-replica bounded in-memory session store; multi-replica production deploys swap in Redis.
 */
import crypto from "node:crypto";
import http, { type IncomingMessage, type ServerResponse } from "node:http";

const PORT = Number(process.env.PORT ?? 8092);
const APP_ENV = (process.env.APP_ENV ?? "local").toLowerCase();
const ENABLE_DEV_AUTH = process.env.ENABLE_DEV_AUTH === "true";
const IDENTITY_URL = (process.env.IDENTITY_URL ?? "http://identity-auth-service:8101").replace(/\/$/, "");
const ENTITLEMENT_URL = (process.env.ENTITLEMENT_URL ?? "http://org-entitlement-service:8102").replace(/\/$/, "");
const OIDC_CLIENT_ID = process.env.OIDC_CLIENT_ID ?? "org-entitlement-admin";
const OIDC_CLIENT_SECRET = process.env.OIDC_CLIENT_SECRET ?? "dev_ent_admin_secret_change_in_prod";
const COOKIE_NAME = process.env.SESSION_COOKIE_NAME ?? "srt_ent_admin_session";
const COOKIE_SECURE = process.env.COOKIE_SECURE === "true";
const COOKIE_PATH = process.env.COOKIE_PATH ?? "/";
const SESSION_TTL_MS = Number(process.env.SESSION_TTL_SEC ?? 8 * 3600) * 1000;
const MAX_SESSIONS = Number(process.env.MAX_SESSIONS ?? 1000);
const MAX_BODY_BYTES = Number(process.env.MAX_BODY_BYTES ?? 128 * 1024);
const DOWNSTREAM_TIMEOUT_MS = Number(process.env.DOWNSTREAM_TIMEOUT_MS ?? 10_000);
const DOWNSTREAM_MAX_BYTES = Number(process.env.DOWNSTREAM_MAX_BYTES ?? 2 * 1024 * 1024);
const TRUST_PROXY_HOPS = Math.max(0, Number(process.env.TRUST_PROXY ?? 0) || 0);
const AUTH_RATE_LIMIT_MAX = Number(process.env.AUTH_RATE_LIMIT_MAX ?? 60);
const AUTH_RATE_LIMIT_WINDOW_MS = Number(process.env.AUTH_RATE_LIMIT_WINDOW_SEC ?? 60) * 1000;

if (ENABLE_DEV_AUTH && APP_ENV !== "local") {
  throw new Error("Refusing to start bff-org-entitlement-admin: ENABLE_DEV_AUTH=true is only allowed when APP_ENV=local");
}

const CORR_ID_RE = /^[A-Za-z0-9._-]{1,128}$/;
const SID_RE = /^[A-Za-z0-9_-]{24,64}$/;
const SAFE_SEG_RE = /^[A-Za-z0-9._-]{1,128}$/;
const PERSONA_ID_RE = /^[a-z0-9_]{2,64}$/;
const BASIC_AUTH = `Basic ${Buffer.from(`${OIDC_CLIENT_ID}:${OIDC_CLIENT_SECRET}`, "utf8").toString("base64")}`;

interface SessionData {
  userId: string;
  tenantId?: string;
  accessToken: string;
  refreshToken: string;
  expiresAtMs: number;
  sessionExpiresAtMs: number;
  csrfToken: string;
}

interface RateBucket {
  count: number;
  resetAtMs: number;
}

const sessions = new Map<string, SessionData>();
const rateBuckets = new Map<string, RateBucket>();

interface ProxyMatch {
  upstreamPath: string;
  csrf: boolean;
  allowedQuery?: string[];
}

function logJson(level: "info" | "warn" | "error", fields: Record<string, unknown>): void {
  const line = JSON.stringify({ level, ts: new Date().toISOString(), service: "bff-org-entitlement-admin", ...fields });
  if (level === "error") process.stderr.write(`${line}\n`);
  else process.stdout.write(`${line}\n`);
}

function safeCorrId(req: IncomingMessage): string {
  const raw = req.headers["x-correlation-id"];
  const val = Array.isArray(raw) ? raw[0] : raw;
  return val && CORR_ID_RE.test(val.trim()) ? val.trim() : crypto.randomUUID();
}

function clientIp(req: IncomingMessage): string {
  const socketIp = req.socket.remoteAddress ?? "unknown";
  if (TRUST_PROXY_HOPS <= 0) return socketIp;
  const rawXff = req.headers["x-forwarded-for"];
  const xff = Array.isArray(rawXff) ? rawXff[0] : rawXff;
  if (!xff) return socketIp;
  const parts = xff.split(",").map((p) => p.trim()).filter(Boolean);
  if (parts.length === 0) return socketIp;
  const idx = Math.max(0, parts.length - TRUST_PROXY_HOPS);
  return parts[idx] ?? socketIp;
}

function checkRateLimit(bucketKey: string): { allowed: boolean; retryAfterSec: number } {
  const now = Date.now();
  if (rateBuckets.size > 5000) {
    for (const [k, v] of rateBuckets) {
      if (v.resetAtMs <= now) rateBuckets.delete(k);
    }
  }
  const existing = rateBuckets.get(bucketKey);
  if (!existing || existing.resetAtMs <= now) {
    rateBuckets.set(bucketKey, { count: 1, resetAtMs: now + AUTH_RATE_LIMIT_WINDOW_MS });
    return { allowed: true, retryAfterSec: 0 };
  }
  existing.count += 1;
  const retryAfterSec = Math.max(1, Math.ceil((existing.resetAtMs - now) / 1000));
  return { allowed: existing.count <= AUTH_RATE_LIMIT_MAX, retryAfterSec };
}

function safeEqual(a: string, b: string): boolean {
  const bufA = Buffer.from(a, "utf8");
  const bufB = Buffer.from(b, "utf8");
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

function parseCookies(req: IncomingMessage): Record<string, string> {
  const out: Record<string, string> = {};
  const header = req.headers.cookie;
  if (!header) return out;
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx <= 0) continue;
    const key = part.slice(0, idx).trim();
    const val = part.slice(idx + 1).trim();
    out[key] = decodeURIComponent(val);
  }
  return out;
}

function formatSessionCookie(value: string, maxAgeSec: number): string {
  const parts = [
    `${COOKIE_NAME}=${encodeURIComponent(value)}`,
    `Path=${COOKIE_PATH}`,
    "HttpOnly",
    "SameSite=Strict",
    `Max-Age=${maxAgeSec}`,
  ];
  if (COOKIE_SECURE) parts.push("Secure");
  return parts.join("; ");
}

function extractTenantFromJwt(token: string): string | undefined {
  try {
    const parts = token.split(".");
    if (parts.length < 2) return undefined;
    const payload = JSON.parse(Buffer.from(parts[1], "base64url").toString("utf8"));
    return typeof payload?.srt_tenant_id === "string" ? payload.srt_tenant_id : undefined;
  } catch {
    return undefined;
  }
}

function sendJson(
  res: ServerResponse,
  status: number,
  payload: string,
  contentType: string,
  corrId?: string,
  extraHeaders?: Record<string, string | string[]>,
): void {
  if (res.writableEnded || res.destroyed) return;
  const headers: Record<string, string | number | string[]> = {
    "Content-Type": contentType,
    "Content-Length": Buffer.byteLength(payload),
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    ...(extraHeaders ?? {}),
  };
  if (corrId) headers["X-Correlation-Id"] = corrId;
  res.writeHead(status, headers);
  res.end(payload);
}

function sendEmpty(
  res: ServerResponse,
  status: number,
  corrId?: string,
  extraHeaders?: Record<string, string | string[]>,
): void {
  if (res.writableEnded || res.destroyed) return;
  const headers: Record<string, string | string[]> = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    ...(extraHeaders ?? {}),
  };
  if (corrId) headers["X-Correlation-Id"] = corrId;
  res.writeHead(status, headers);
  res.end();
}

function sendProblem(
  res: ServerResponse,
  status: number,
  code: string,
  title: string,
  corrId: string,
  detail = "",
  extraHeaders?: Record<string, string | string[]>,
): void {
  const body = JSON.stringify({
    type: `https://srt.bank.example/errors/${code}`,
    title,
    status,
    detail,
    code,
    correlationId: corrId,
  });
  sendJson(res, status, body, "application/problem+json; charset=utf-8", corrId, extraHeaders);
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

function pruneSessions(): void {
  const now = Date.now();
  for (const [k, v] of sessions) {
    if (v.sessionExpiresAtMs <= now) sessions.delete(k);
  }
  while (sessions.size >= MAX_SESSIONS) {
    const oldest = sessions.keys().next().value;
    if (!oldest) break;
    sessions.delete(oldest);
  }
}

async function revokeRefreshToken(refreshToken: string): Promise<void> {
  try {
    await fetch(`${IDENTITY_URL}/oauth/revoke`, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        Authorization: BASIC_AUTH,
      },
      body: new URLSearchParams({ token: refreshToken }).toString(),
      signal: AbortSignal.timeout(5_000),
    });
  } catch {
    // Best-effort revocation on logout.
  }
}

async function getActiveSession(req: IncomingMessage): Promise<{ sid: string; data: SessionData } | null> {
  const sid = parseCookies(req)[COOKIE_NAME];
  if (!sid || !SID_RE.test(sid)) return null;
  const data = sessions.get(sid);
  if (!data) return null;
  if (Date.now() >= data.sessionExpiresAtMs) {
    sessions.delete(sid);
    return null;
  }
  if (Date.now() > data.expiresAtMs - 30_000) {
    try {
      const resp = await fetch(`${IDENTITY_URL}/oauth/token`, {
        method: "POST",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
          Authorization: BASIC_AUTH,
        },
        body: new URLSearchParams({
          grant_type: "refresh_token",
          refresh_token: data.refreshToken,
        }).toString(),
        signal: AbortSignal.timeout(DOWNSTREAM_TIMEOUT_MS),
      });
      if (!resp.ok) {
        sessions.delete(sid);
        return null;
      }
      const tok = (await resp.json()) as { access_token: string; refresh_token?: string; expires_in: number };
      data.accessToken = tok.access_token;
      if (tok.refresh_token) data.refreshToken = tok.refresh_token;
      data.expiresAtMs = Date.now() + tok.expires_in * 1000;
      data.tenantId = data.tenantId ?? extractTenantFromJwt(tok.access_token);
    } catch {
      sessions.delete(sid);
      return null;
    }
  }
  return { sid, data };
}

function safeSeg(raw: string): string | null {
  try {
    const decoded = decodeURIComponent(raw);
    return SAFE_SEG_RE.test(decoded) ? encodeURIComponent(decoded) : null;
  } catch {
    return null;
  }
}

function matchOrgRoute(method: string, pathname: string): ProxyMatch | null {
  const staticRoutes: Record<string, { path: string; csrf: boolean; query?: string[] }> = {
    "GET /api/v1/org-units": { path: "/v1/org-units", csrf: false, query: ["includeInactive"] },
    "POST /api/v1/org-units": { path: "/v1/org-units", csrf: true },
    "GET /api/v1/teams": { path: "/v1/teams", csrf: false },
    "POST /api/v1/teams": { path: "/v1/teams", csrf: true },
    "GET /api/v1/queues": { path: "/v1/queues", csrf: false, query: ["search", "includeInactive"] },
    "POST /api/v1/queues": { path: "/v1/queues", csrf: true },
    "GET /api/v1/queue-grants": { path: "/v1/queue-grants", csrf: false },
    "POST /api/v1/queue-grants": { path: "/v1/queue-grants", csrf: true },
    "GET /api/v1/users": { path: "/v1/users", csrf: false },
    "POST /api/v1/users": { path: "/v1/users", csrf: true },
    "GET /api/v1/roles": { path: "/v1/roles", csrf: false },
    "POST /api/v1/roles": { path: "/v1/roles", csrf: true },
    "GET /api/v1/role-assignments": { path: "/v1/role-assignments", csrf: false },
    "POST /api/v1/role-assignments": { path: "/v1/role-assignments", csrf: true },
    "GET /api/v1/delegations": { path: "/v1/delegations", csrf: false },
    "POST /api/v1/delegations": { path: "/v1/delegations", csrf: true },
    "GET /api/v1/barrier-clearances": { path: "/v1/barrier-clearances", csrf: false },
    "POST /api/v1/barrier-clearances": { path: "/v1/barrier-clearances", csrf: true },
    "POST /api/v1/authz/check": { path: "/v1/authz/check", csrf: true },
    "GET /api/v1/sensitivity-tiers/lookup": { path: "/v1/sensitivity-tiers/lookup", csrf: false, query: ["q", "limit"] },
  };
  const exact = staticRoutes[`${method} ${pathname}`];
  if (exact) return { upstreamPath: exact.path, csrf: exact.csrf, allowedQuery: exact.query };

  const patterns: { re: RegExp; method: string; build: (m: RegExpMatchArray) => string | null; csrf: boolean }[] = [
    { re: /^\/api\/v1\/org-units\/([^/]+)$/, method: "PATCH", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/org-units/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/teams\/([^/]+)$/, method: "PATCH", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/teams/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/teams\/([^/]+)\/members$/, method: "POST", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/teams/${a}/members` : null; }, csrf: true },
    { re: /^\/api\/v1\/teams\/([^/]+)\/members\/([^/]+)$/, method: "DELETE", build: (m) => { const a = safeSeg(m[1]); const b = safeSeg(m[2]); return a && b ? `/v1/teams/${a}/members/${b}` : null; }, csrf: true },
    { re: /^\/api\/v1\/queues\/([^/]+)$/, method: "PATCH", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/queues/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/queue-grants\/([^/]+)$/, method: "DELETE", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/queue-grants/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/users\/([^/]+)$/, method: "PATCH", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/users/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/users\/([^/]+)\/profile$/, method: "GET", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/users/${a}/profile` : null; }, csrf: false },
    { re: /^\/api\/v1\/roles\/([^/]+)$/, method: "PATCH", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/roles/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/roles\/([^/]+)$/, method: "DELETE", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/roles/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/role-assignments\/([^/]+)$/, method: "DELETE", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/role-assignments/${a}` : null; }, csrf: true },
    { re: /^\/api\/v1\/delegations\/([^/]+)\/revoke$/, method: "POST", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/delegations/${a}/revoke` : null; }, csrf: true },
    { re: /^\/api\/v1\/barrier-clearances\/([^/]+)\/revoke$/, method: "POST", build: (m) => { const a = safeSeg(m[1]); return a ? `/v1/barrier-clearances/${a}/revoke` : null; }, csrf: true },
  ];

  for (const p of patterns) {
    if (p.method !== method) continue;
    const m = pathname.match(p.re);
    if (!m) continue;
    const upstreamPath = p.build(m);
    if (!upstreamPath) return null;
    return { upstreamPath, csrf: p.csrf };
  }
  return null;
}

async function fetchUpstream(
  url: string,
  sess: SessionData | null,
  corrId: string,
  init: RequestInit = {},
): Promise<{ status: number; contentType: string; text: string }> {
  const headers: Record<string, string> = {
    "X-Correlation-Id": corrId,
    ...(init.headers as Record<string, string> | undefined),
  };
  if (sess) {
    headers["Authorization"] = `Bearer ${sess.accessToken}`;
    if (sess.tenantId) headers["X-Tenant-Id"] = sess.tenantId;
  }
  const resp = await fetch(url, {
    ...init,
    headers,
    signal: AbortSignal.timeout(DOWNSTREAM_TIMEOUT_MS),
  });
  const text = await readBoundedUpstream(resp);
  return {
    status: resp.status,
    contentType: resp.headers.get("content-type") ?? "application/json; charset=utf-8",
    text,
  };
}

async function handleRequest(req: IncomingMessage, res: ServerResponse, corrId: string): Promise<number> {
  const method = (req.method ?? "GET").toUpperCase();
  let parsedUrl: URL;
  try {
    parsedUrl = new URL(req.url ?? "/", "http://localhost");
  } catch {
    sendProblem(res, 400, "ERR_INVALID_URL", "Invalid request URL", corrId);
    return 400;
  }
  const pathname = parsedUrl.pathname;

  if (method === "GET" && (pathname === "/health/live" || pathname === "/health/ready")) {
    sendJson(
      res,
      200,
      JSON.stringify({ status: "ok", service: "bff-org-entitlement-admin" }),
      "application/json; charset=utf-8",
    );
    return 200;
  }

  // Local-only dev persona login endpoints
  if (ENABLE_DEV_AUTH && APP_ENV === "local") {
    if (method === "GET" && pathname === "/api/v1/auth/dev-personas") {
      try {
        const up = await fetchUpstream(`${IDENTITY_URL}/dev/personas`, null, corrId);
        sendJson(res, up.status, up.text, up.contentType, corrId);
        return up.status;
      } catch {
        sendProblem(res, 503, "ERR_UPSTREAM_UNAVAILABLE", "Identity service unavailable", corrId);
        return 503;
      }
    }

    if (method === "POST" && pathname === "/api/v1/auth/dev-persona") {
      const rl = checkRateLimit(`dev-persona:${clientIp(req)}`);
      if (!rl.allowed) {
        sendProblem(res, 429, "ERR_RATE_LIMITED", "Too many authentication requests", corrId, "", {
          "Retry-After": String(rl.retryAfterSec),
        });
        return 429;
      }
      let rawBody: string;
      try {
        rawBody = await readBoundedBody(req);
      } catch {
        sendProblem(res, 400, "ERR_INVALID_BODY", "Invalid request body", corrId);
        return 400;
      }
      let personaId = "";
      try {
        const obj = JSON.parse(rawBody || "{}") as { personaId?: unknown };
        personaId = typeof obj.personaId === "string" ? obj.personaId : "";
      } catch {
        sendProblem(res, 400, "ERR_INVALID_JSON", "Request body must be valid JSON", corrId);
        return 400;
      }
      if (!PERSONA_ID_RE.test(personaId)) {
        sendProblem(res, 400, "ERR_INVALID_PERSONA", "Invalid personaId", corrId);
        return 400;
      }

      let loginUp: { status: number; contentType: string; text: string };
      try {
        loginUp = await fetchUpstream(`${IDENTITY_URL}/dev/personas/login`, null, corrId, {
          method: "POST",
          headers: { "Content-Type": "application/json", Authorization: BASIC_AUTH },
          body: JSON.stringify({ personaId }),
        });
      } catch {
        sendProblem(res, 503, "ERR_UPSTREAM_UNAVAILABLE", "Identity service unavailable", corrId);
        return 503;
      }
      if (loginUp.status !== 200) {
        sendJson(res, loginUp.status, loginUp.text, loginUp.contentType, corrId);
        return loginUp.status;
      }
      const loginJson = JSON.parse(loginUp.text) as {
        access_token: string;
        refresh_token: string;
        expires_in: number;
        persona: { srt_user_id: string; tenant_id?: string };
      };

      const oldSid = parseCookies(req)[COOKIE_NAME];
      if (oldSid && sessions.has(oldSid)) {
        const old = sessions.get(oldSid)!;
        sessions.delete(oldSid);
        void revokeRefreshToken(old.refreshToken);
      }

      pruneSessions();
      const sid = crypto.randomBytes(24).toString("base64url");
      const csrf = crypto.randomBytes(24).toString("base64url");
      const sess: SessionData = {
        userId: loginJson.persona.srt_user_id,
        tenantId: loginJson.persona.tenant_id ?? extractTenantFromJwt(loginJson.access_token),
        accessToken: loginJson.access_token,
        refreshToken: loginJson.refresh_token,
        expiresAtMs: Date.now() + loginJson.expires_in * 1000,
        sessionExpiresAtMs: Date.now() + SESSION_TTL_MS,
        csrfToken: csrf,
      };
      sessions.set(sid, sess);

      let profUp: { status: number; contentType: string; text: string };
      try {
        profUp = await fetchUpstream(
          `${ENTITLEMENT_URL}/v1/users/${encodeURIComponent(sess.userId)}/profile`,
          sess,
          corrId,
        );
      } catch {
        sessions.delete(sid);
        sendProblem(res, 503, "ERR_UPSTREAM_UNAVAILABLE", "Entitlement service unavailable", corrId);
        return 503;
      }
      if (profUp.status !== 200) {
        sessions.delete(sid);
        sendJson(res, profUp.status, profUp.text, profUp.contentType, corrId);
        return profUp.status;
      }
      const prof = JSON.parse(profUp.text) as Record<string, unknown>;
      const payload = JSON.stringify({ ...prof, csrfToken: csrf });
      sendJson(res, 200, payload, "application/json; charset=utf-8", corrId, {
        "Set-Cookie": formatSessionCookie(sid, Math.floor(SESSION_TTL_MS / 1000)),
      });
      return 200;
    }
  }

  if (method === "GET" && pathname === "/api/v1/auth/me") {
    const active = await getActiveSession(req);
    if (!active) {
      sendProblem(res, 401, "ERR_UNAUTHENTICATED", "Authentication required", corrId);
      return 401;
    }
    try {
      const profUp = await fetchUpstream(
        `${ENTITLEMENT_URL}/v1/users/${encodeURIComponent(active.data.userId)}/profile`,
        active.data,
        corrId,
      );
      if (profUp.status !== 200) {
        sendJson(res, profUp.status, profUp.text, profUp.contentType, corrId);
        return profUp.status;
      }
      const prof = JSON.parse(profUp.text) as Record<string, unknown>;
      sendJson(
        res,
        200,
        JSON.stringify({ ...prof, csrfToken: active.data.csrfToken }),
        "application/json; charset=utf-8",
        corrId,
      );
      return 200;
    } catch {
      sendProblem(res, 503, "ERR_UPSTREAM_UNAVAILABLE", "Entitlement service unavailable", corrId);
      return 503;
    }
  }

  if (method === "POST" && pathname === "/api/v1/auth/logout") {
    const rl = checkRateLimit(`logout:${clientIp(req)}`);
    if (!rl.allowed) {
      sendProblem(res, 429, "ERR_RATE_LIMITED", "Too many logout requests", corrId, "", {
        "Retry-After": String(rl.retryAfterSec),
      });
      return 429;
    }
    const active = await getActiveSession(req);
    if (!active) {
      sendProblem(res, 401, "ERR_UNAUTHENTICATED", "Authentication required", corrId);
      return 401;
    }
    const hdrCsrf = String(req.headers["x-csrf-token"] ?? "");
    if (!hdrCsrf || !safeEqual(hdrCsrf, active.data.csrfToken)) {
      sendProblem(res, 403, "ERR_CSRF_INVALID", "Missing or invalid CSRF token", corrId);
      return 403;
    }
    sessions.delete(active.sid);
    void revokeRefreshToken(active.data.refreshToken);
    sendEmpty(res, 204, corrId, { "Set-Cookie": formatSessionCookie("", 0) });
    return 204;
  }

  const matched = matchOrgRoute(method, pathname);
  if (!matched) {
    sendProblem(res, 404, "ERR_NOT_FOUND", "Route not found", corrId);
    return 404;
  }

  const active = await getActiveSession(req);
  if (!active) {
    sendProblem(res, 401, "ERR_UNAUTHENTICATED", "Authentication required", corrId);
    return 401;
  }
  if (matched.csrf) {
    const hdrCsrf = String(req.headers["x-csrf-token"] ?? "");
    if (!hdrCsrf || !safeEqual(hdrCsrf, active.data.csrfToken)) {
      sendProblem(res, 403, "ERR_CSRF_INVALID", "Missing or invalid CSRF token", corrId);
      return 403;
    }
  }

  const qs = new URLSearchParams();
  if (matched.allowedQuery) {
    for (const key of matched.allowedQuery) {
      const val = parsedUrl.searchParams.get(key);
      if (val !== null && val !== "") qs.set(key, val);
    }
  }
  const suffix = qs.toString();
  const targetUrl = `${ENTITLEMENT_URL}${matched.upstreamPath}${suffix ? `?${suffix}` : ""}`;

  let bodyToSend: string | undefined;
  const initHeaders: Record<string, string> = {};
  const tp = req.headers["traceparent"];
  if (typeof tp === "string" && tp.length <= 128) initHeaders["traceparent"] = tp;

  if (method === "POST" || method === "PATCH" || method === "PUT") {
    let rawBody: string;
    try {
      rawBody = await readBoundedBody(req);
    } catch (err) {
      if (err instanceof Error && err.message === "BODY_TOO_LARGE") {
        sendProblem(res, 413, "ERR_PAYLOAD_TOO_LARGE", "Request body exceeds size limit", corrId);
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
      initHeaders["Content-Type"] = "application/json";
    }
  }

  try {
    const up = await fetchUpstream(targetUrl, active.data, corrId, {
      method,
      headers: initHeaders,
      body: bodyToSend,
    });
    if (up.text.length === 0) {
      sendJson(res, up.status, "null", "application/json; charset=utf-8", corrId);
    } else if (up.contentType.includes("json")) {
      sendJson(res, up.status, up.text, up.contentType, corrId);
    } else {
      sendJson(res, up.status, JSON.stringify({ detail: up.text }), "application/json; charset=utf-8", corrId);
    }
    return up.status;
  } catch (err) {
    logJson("warn", {
      msg: "org-entitlement-service request failed",
      route: matched.upstreamPath,
      corrId,
      errName: err instanceof Error ? err.name : "Error",
    });
    sendProblem(res, 503, "ERR_UPSTREAM_UNAVAILABLE", "Org & Entitlement service unavailable", corrId);
    return 503;
  }
}

const server = http.createServer((req, res) => {
  const corrId = safeCorrId(req);
  void handleRequest(req, res, corrId)
    .then((status) => {
      const route = (req.url ?? "/").split("?")[0];
      if (!route.startsWith("/health/")) {
        logJson("info", { method: req.method, route, status, corrId });
      }
    })
    .catch((err) => {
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
