import { useEffect, useRef, useState } from "react";
import { apiFetch, getCsrfToken } from "../api/client";

interface Props {
  flash: (kind: "ok" | "err" | "warn", msg: string) => void;
  theme?: "light" | "dark";
}

interface LookupOption {
  value: string;
  label: string;
}

interface OrgAdminElement extends HTMLElement {
  apiBaseUrl: string;
  csrfToken: string;
  calendarOptions: LookupOption[];
  theme: "light" | "dark";
}

const WC_TAG = "srt-org-entitlement-admin";
const WC_SRC = "/entitlement-admin/wc.js";

let wcLoadPromise: Promise<void> | null = null;

function ensureWebComponentLoaded(): Promise<void> {
  if (customElements.get(WC_TAG)) return Promise.resolve();
  if (!wcLoadPromise) {
    wcLoadPromise = new Promise<void>((resolve, reject) => {
      const existing = document.querySelector<HTMLScriptElement>(`script[data-srt-wc="${WC_TAG}"]`);
      if (existing) {
        customElements.whenDefined(WC_TAG).then(() => resolve()).catch(reject);
        return;
      }
      const script = document.createElement("script");
      script.type = "module";
      script.src = WC_SRC;
      script.dataset.srtWc = WC_TAG;
      script.onload = () => {
        customElements.whenDefined(WC_TAG).then(() => resolve()).catch(reject);
      };
      script.onerror = () => {
        wcLoadPromise = null;
        reject(new Error(`Failed to load ${WC_SRC}`));
      };
      document.head.appendChild(script);
    });
  }
  return wcLoadPromise;
}

declare global {
  namespace JSX {
    interface IntrinsicElements {
      "srt-org-entitlement-admin": any;
    }
  }
}

/**
 * Host wrapper that embeds the standalone <srt-org-entitlement-admin> Web Component
 * using bff-web's authenticated session (Option 1a: zero double-login, zero new deps).
 */
export function OrgAdminPage({ flash, theme = "light" }: Props) {
  const [ready, setReady] = useState<boolean>(() => Boolean(customElements.get(WC_TAG)));
  const [loadError, setLoadError] = useState<string | null>(null);
  const [calendarOptions, setCalendarOptions] = useState<LookupOption[]>([]);
  const elRef = useRef<OrgAdminElement | null>(null);
  const flashRef = useRef(flash);
  flashRef.current = flash;

  useEffect(() => {
    let cancelled = false;
    ensureWebComponentLoaded()
      .then(() => {
        if (!cancelled) setReady(true);
      })
      .catch((err: any) => {
        if (!cancelled) setLoadError(err?.message || "Failed loading Org Admin component");
      });
    apiFetch<{ items: LookupOption[] }>("/catalog/lookups/business_calendars?limit=100")
      .then((res) => {
        if (!cancelled) setCalendarOptions(res.items ?? []);
      })
      .catch(() => {
        if (!cancelled) setCalendarOptions([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const el = elRef.current;
    if (!ready || !el) return;
    el.apiBaseUrl = "/api/v1/admin/org";
    el.csrfToken = getCsrfToken();
    el.calendarOptions = calendarOptions;
    el.theme = theme;
    const onNotify = (ev: Event) => {
      const detail = (ev as CustomEvent<{ kind: "ok" | "err" | "warn"; message: string }>).detail;
      if (detail) flashRef.current(detail.kind, detail.message);
    };
    el.addEventListener("srt-notify", onNotify);
    return () => el.removeEventListener("srt-notify", onNotify);
  }, [ready, calendarOptions, theme]);

  if (loadError) {
    return (
      <div className="banner banner-err">
        <span>Unable to load standalone Org &amp; Entitlement Admin UI: {loadError}</span>
      </div>
    );
  }

  if (!ready) {
    return <div className="card muted">Loading Org &amp; Entitlement Admin UI…</div>;
  }

  return (
    <srt-org-entitlement-admin
      ref={elRef}
      api-base-url="/api/v1/admin/org"
      theme={theme}
      sync-url="true"
      base-path="/admin/org"
    />
  );
}
