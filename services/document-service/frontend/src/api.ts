export interface ApiClientConfig {
  baseUrl: string;
  getCsrfToken: () => string;
  getHeaders?: () => Record<string, string>;
}

export interface ApiClient {
  fetch: <T = any>(path: string, init?: RequestInit) => Promise<T>;
}

export function createApiClient(config: ApiClientConfig): ApiClient {
  return {
    async fetch<T = any>(path: string, init: RequestInit = {}): Promise<T> {
      const base = config.baseUrl.replace(/\/$/, "");
      const normPath = path.startsWith("/") ? path : `/${path}`;
      const method = (init.method ?? "GET").toUpperCase();
      const headers: Record<string, string> = {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(config.getHeaders?.() ?? {}),
        ...(init.headers as Record<string, string> | undefined),
      };
      const csrf = config.getCsrfToken();
      if (csrf && method !== "GET" && method !== "HEAD") {
        headers["X-CSRF-Token"] = csrf;
      }

      const resp = await window.fetch(`${base}${normPath}`, {
        ...init,
        credentials: "include",
        headers,
      });
      if (resp.status === 204) return undefined as T;
      const text = await resp.text();
      let data: any = null;
      if (text) {
        try {
          data = JSON.parse(text);
        } catch {
          data = { detail: text };
        }
      }
      if (!resp.ok) {
        let msg = `Request failed (${resp.status})`;
        if (typeof data?.detail === "string" && data.detail.trim()) {
          msg = data.detail;
        } else if (Array.isArray(data?.detail) && data.detail.length > 0) {
          msg = data.detail
            .map((item: any) => {
              const loc = Array.isArray(item?.loc) ? item.loc.slice(1).join(".") : "";
              return loc ? `${loc}: ${item.msg}` : item?.msg || JSON.stringify(item);
            })
            .join("; ");
        } else if (typeof data?.title === "string") {
          msg = data.title;
        }
        const err = new Error(msg) as Error & { status?: number; code?: string };
        err.status = resp.status;
        err.code = data?.code;
        throw err;
      }
      return data as T;
    },
  };
}
