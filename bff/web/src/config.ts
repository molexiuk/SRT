/** Environment configuration and downstream service URLs for bff-web. */

function parseTrustProxy(
  raw: string | undefined,
): boolean | string | string[] | ((address: string, hop: number) => boolean) {
  const val = (raw ?? "false").trim();
  if (val === "" || val.toLowerCase() === "false" || val === "0") return false;
  if (val.toLowerCase() === "true") return true;
  if (/^\d+$/.test(val)) {
    const maxHops = Number(val);
    return (_address: string, hop: number) => hop < maxHops;
  }
  if (val.includes(",")) {
    return val
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }
  return val;
}

export const PORT = Number(process.env.PORT ?? 8080);
export const APP_ENV = (process.env.APP_ENV ?? "local").toLowerCase();
export const ENABLE_DEV_AUTH = process.env.ENABLE_DEV_AUTH === "true";
export const TRUST_PROXY = parseTrustProxy(process.env.TRUST_PROXY);
export const AUTH_RATE_LIMIT_MAX = Number(process.env.AUTH_RATE_LIMIT_MAX ?? 60);
export const AUTH_RATE_LIMIT_WINDOW_SEC = Number(process.env.AUTH_RATE_LIMIT_WINDOW_SEC ?? 60);
export const PUBLIC_APP_BASE_URL = (process.env.PUBLIC_APP_BASE_URL ?? "http://localhost:8088").replace(/\/$/, "");
export const CORS_ALLOWED_ORIGINS = new Set(
  (process.env.CORS_ALLOWED_ORIGINS ?? PUBLIC_APP_BASE_URL)
    .split(",")
    .map((o) => o.trim().replace(/\/$/, ""))
    .filter(Boolean),
);
export const REDIS_URL = process.env.REDIS_URL ?? "redis://redis:6379/0";
export const OIDC_CLIENT_ID = process.env.OIDC_CLIENT_ID ?? "bff-web";
export const OIDC_CLIENT_SECRET = process.env.OIDC_CLIENT_SECRET ?? "dev_bff_secret_change_in_prod";
export const COOKIE_SECURE = (process.env.COOKIE_SECURE ?? "false") === "true";
export const SESSION_COOKIE = "srt_session";
export const SESSION_TTL_SEC = 8 * 3600;
export const DOWNSTREAM_TIMEOUT_MS = Number(process.env.DOWNSTREAM_TIMEOUT_MS ?? 10_000);
export const DOWNSTREAM_MAX_BYTES = Number(process.env.DOWNSTREAM_MAX_BYTES ?? 5 * 1024 * 1024);
export const SSE_CHANNEL = process.env.SSE_CHANNEL ?? "srt:sse:events";

export const URLS = {
  identity: (process.env.IDENTITY_URL ?? "http://identity-auth-service:8101").replace(/\/$/, ""),
  entitlement: (process.env.ENTITLEMENT_URL ?? "http://org-entitlement-service:8102").replace(/\/$/, ""),
  catalog: (process.env.CATALOG_URL ?? "http://catalog-config-service:8103").replace(/\/$/, ""),
  request: (process.env.REQUEST_URL ?? "http://request-service:8104").replace(/\/$/, ""),
  workflow: (process.env.WORKFLOW_URL ?? "http://workflow-task-service:8105").replace(/\/$/, ""),
  document: (process.env.DOCUMENT_URL ?? "http://document-service:8106").replace(/\/$/, ""),
  notification: (process.env.NOTIFICATION_URL ?? "http://notification-service:8107").replace(/\/$/, ""),
  audit: (process.env.AUDIT_URL ?? "http://audit-service:8108").replace(/\/$/, ""),
  customer: (process.env.CUSTOMER_URL ?? "http://customer-service:8109").replace(/\/$/, ""),
  product: (process.env.PRODUCT_URL ?? "http://product-service:8110").replace(/\/$/, ""),
};
