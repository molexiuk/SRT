/** Environment configuration and downstream service URLs for bff-web. */

export const PORT = Number(process.env.PORT ?? 8080);
export const REDIS_URL = process.env.REDIS_URL ?? "redis://redis:6379/0";
export const COOKIE_SECURE = (process.env.COOKIE_SECURE ?? "false") === "true";
export const SESSION_COOKIE = "srt_session";
export const SESSION_TTL_SEC = 8 * 3600;
export const PUBLIC_UPLOAD_RATE_LIMIT = Number(process.env.PUBLIC_UPLOAD_RATE_LIMIT ?? 30);
export const PUBLIC_UPLOAD_RATE_WINDOW_SEC = Number(process.env.PUBLIC_UPLOAD_RATE_WINDOW_SEC ?? 60);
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
