let csrfToken = "";

export function setCsrfToken(token: string) {
  csrfToken = token;
}

export function getCsrfToken(): string {
  return csrfToken;
}

export async function sha256Hex(file: File): Promise<string> {
  const buf = await file.arrayBuffer();
  const digest = await crypto.subtle.digest("SHA-256", buf);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export async function apiFetch<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    ...(init.body ? { "Content-Type": "application/json" } : {}),
    ...(init.headers as Record<string, string> | undefined),
  };
  const method = (init.method ?? "GET").toUpperCase();
  if (csrfToken && method !== "GET" && method !== "HEAD" && !path.startsWith("/public-upload")) {
    headers["X-CSRF-Token"] = csrfToken;
  }
  const resp = await fetch(`/api/v1${path}`, {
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
    const err = new Error(msg) as Error & { status?: number; code?: string; errors?: any[] };
    err.status = resp.status;
    err.code = data?.code;
    err.errors = data?.errors;
    throw err;
  }
  return data as T;
}
