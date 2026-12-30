import { useEffect, useRef, useState } from "react";
import { apiFetch, getCsrfToken } from "../api/client";

interface Props {
  flash: (kind: "ok" | "err" | "warn", msg: string) => void;
  theme?: "light" | "dark";
  initialTab?: "documents" | "types" | "formats";
  syncUrl?: boolean;
}

interface LookupOption {
  value: string;
  label: string;
}

interface DocumentAdminElement extends HTMLElement {
  apiBaseUrl: string;
  csrfToken: string;
  sensitivityTiers: LookupOption[];
  theme: "light" | "dark";
}

const WC_TAG = "srt-document-admin";
const WC_SRC = "/document-admin/wc.js";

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
      "srt-document-admin": any;
    }
  }
}

/**
 * Host wrapper that embeds the standalone <srt-document-admin> Web Component
 * using bff-web's authenticated session (zero double-login, zero new frontend deps).
 */
export function DocumentAdminPage({
  flash,
  theme = "light",
  initialTab = "documents",
  syncUrl = true,
}: Props) {
  const [ready, setReady] = useState<boolean>(() => Boolean(customElements.get(WC_TAG)));
  const [loadError, setLoadError] = useState<string | null>(null);
  const [sensitivityTiers, setSensitivityTiers] = useState<LookupOption[]>([]);
  const elRef = useRef<DocumentAdminElement | null>(null);
  const flashRef = useRef(flash);
  flashRef.current = flash;

  useEffect(() => {
    let cancelled = false;
    ensureWebComponentLoaded()
      .then(() => {
        if (!cancelled) setReady(true);
      })
      .catch((err: any) => {
        if (!cancelled) setLoadError(err?.message || "Failed loading Document Admin component");
      });
    apiFetch<{ items: LookupOption[] }>("/catalog/lookups/sensitivity_tiers?limit=50")
      .then((res) => {
        if (!cancelled) setSensitivityTiers(res.items ?? []);
      })
      .catch(() => {
        if (!cancelled) setSensitivityTiers([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const el = elRef.current;
    if (!ready || !el) return;
    el.apiBaseUrl = "/api/v1";
    el.csrfToken = getCsrfToken();
    el.sensitivityTiers = sensitivityTiers;
    el.theme = theme;
    const onNotify = (ev: Event) => {
      const detail = (ev as CustomEvent<{ kind: "ok" | "err" | "warn"; message: string }>).detail;
      if (detail) flashRef.current(detail.kind, detail.message);
    };
    el.addEventListener("srt-notify", onNotify);
    return () => el.removeEventListener("srt-notify", onNotify);
  }, [ready, sensitivityTiers, theme]);

  if (loadError) {
    return (
      <div className="banner banner-err">
        <span>Unable to load standalone Document Governance UI: {loadError}</span>
      </div>
    );
  }

  if (!ready) {
    return <div className="card muted">Loading Document Governance Console…</div>;
  }

  return (
    <srt-document-admin
      ref={elRef}
      api-base-url="/api/v1"
      initial-tab={initialTab}
      theme={theme}
      sync-url={syncUrl ? "true" : "false"}
      base-path={syncUrl ? "/admin/documents" : undefined}
    />
  );
}
