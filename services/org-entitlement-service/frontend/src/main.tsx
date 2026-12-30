import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { LogOut, Moon, ShieldCheck, Sun } from "lucide-react";
import { createApiClient } from "./api";
import type { FlashKind } from "./types";
import { defineOrgEntitlementAdminElement, type SrtOrgEntitlementAdminElement } from "./wc";

defineOrgEntitlementAdminElement();

const BASE_PREFIX = window.location.pathname.startsWith("/entitlement-admin") ? "/entitlement-admin" : "";
const API_BASE_URL = `${BASE_PREFIX}/api/v1`;

type Theme = "light" | "dark";

function readInitialTheme(): Theme {
  try {
    const saved = localStorage.getItem("srt:theme");
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // ignore storage errors
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function initialsOf(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("") || "?";
}

interface StandaloneSession {
  userId: string;
  displayName: string;
  email: string;
  tenantId?: string;
  csrfToken: string;
  orgUnit?: { code: string; name: string };
  permissions?: string[];
}

interface PersonaItem {
  persona_id: string;
  display_name: string;
  email: string;
  title?: string;
}

const SHELL_CSS = `
:root {
  color-scheme: light;
  --sa-bg: #f4f6fa;
  --sa-surface: #ffffff;
  --sa-text: #0f172a;
  --sa-muted: #64748b;
  --sa-border: #e2e8f0;
  --sa-accent: #2563eb;
  --sa-hover: #f8fbff;
}
[data-theme="dark"] {
  color-scheme: dark;
  --sa-bg: #0b1120;
  --sa-surface: #111a2e;
  --sa-text: #e2e8f0;
  --sa-muted: #8ea0b8;
  --sa-border: #223049;
  --sa-accent: #3b82f6;
  --sa-hover: #172540;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--sa-bg);
  color: var(--sa-text);
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  font-size: 13.5px;
  -webkit-font-smoothing: antialiased;
  transition: background-color 0.2s ease, color 0.2s ease;
}
.sa-topbar {
  position: sticky; top: 0; z-index: 20;
  background: #0b1220;
  color: #f8fafc;
  padding: 12px 24px;
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  border-bottom: 1px solid rgba(255,255,255,0.08);
}
.sa-brand { display: flex; align-items: center; gap: 11px; font-weight: 700; font-size: 14.5px; letter-spacing: -0.01em; }
.sa-brand-mark {
  width: 32px; height: 32px; border-radius: 9px;
  background: linear-gradient(135deg, #2563eb 0%, #4f46e5 100%);
  display: inline-flex; align-items: center; justify-content: center;
  box-shadow: 0 4px 12px rgba(37,99,235,0.35);
}
.sa-sub { font-size: 11px; color: #8ea0b8; font-weight: 500; }
.sa-content { padding: 20px 24px 36px; max-width: 1580px; margin: 0 auto; }
.sa-btn {
  background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.14);
  color: #f1f5f9; border-radius: 7px; padding: 6px 11px; font-size: 12px; font-weight: 600;
  cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
  transition: background 0.14s, border-color 0.14s;
}
.sa-btn:hover { background: rgba(255,255,255,0.15); border-color: rgba(255,255,255,0.24); }
.sa-btn-icon { width: 30px; height: 30px; padding: 0; justify-content: center; }
.sa-avatar {
  width: 30px; height: 30px; border-radius: 50%;
  background: linear-gradient(135deg, #1d4ed8 0%, #6366f1 100%);
  color: #fff; font-size: 11px; font-weight: 700;
  display: inline-flex; align-items: center; justify-content: center;
}
.sa-banner { display: flex; align-items: center; gap: 8px; padding: 10px 14px; border-radius: 9px; font-size: 12.5px; font-weight: 500; margin-bottom: 14px; }
.sa-banner-ok { background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; }
.sa-banner-err { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }
.sa-banner-warn { background: #fffbeb; border: 1px solid #fcd34d; color: #92400e; }
.sa-login {
  min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 28px;
  background-color: #070d19;
  background-image:
    radial-gradient(at 15% 15%, rgba(37,99,235,0.24) 0px, transparent 52%),
    radial-gradient(at 85% 80%, rgba(79,70,229,0.22) 0px, transparent 50%),
    linear-gradient(rgba(148,163,184,0.05) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148,163,184,0.05) 1px, transparent 1px);
  background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
}
.sa-login-box {
  background: var(--sa-surface); border: 1px solid var(--sa-border);
  border-radius: 16px; padding: 32px; max-width: 820px; width: 100%;
  box-shadow: 0 28px 64px rgba(0,0,0,0.45);
}
.sa-eyebrow {
  display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px;
  border-radius: 999px; font-size: 11px; font-weight: 600;
  background: rgba(37,99,235,0.12); color: #2563eb; border: 1px solid rgba(37,99,235,0.25);
  margin-bottom: 12px;
}
.sa-persona-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(235px, 1fr)); gap: 11px; margin-top: 20px; }
.sa-persona-card {
  border: 1px solid var(--sa-border); border-radius: 11px; padding: 13px; text-align: left;
  background: var(--sa-surface); color: var(--sa-text); cursor: pointer;
  display: flex; align-items: flex-start; gap: 11px;
  transition: border-color 0.14s, background 0.14s, transform 0.12s, box-shadow 0.14s;
}
.sa-persona-card:hover { border-color: var(--sa-accent); background: var(--sa-hover); transform: translateY(-1px); box-shadow: 0 4px 14px rgba(15,23,42,0.08); }
`;

function StandaloneShell() {
  const [booting, setBooting] = useState(true);
  const [session, setSession] = useState<StandaloneSession | null>(null);
  const [personas, setPersonas] = useState<PersonaItem[]>([]);
  const [banner, setBanner] = useState<{ kind: FlashKind; message: string } | null>(null);
  const [theme, setTheme] = useState<Theme>(readInitialTheme);
  const wcRef = useRef<SrtOrgEntitlementAdminElement | null>(null);
  const csrfRef = useRef("");

  const api = useRef(
    createApiClient({
      baseUrl: API_BASE_URL,
      getCsrfToken: () => csrfRef.current,
    }),
  ).current;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("srt:theme", theme);
    } catch {
      // ignore
    }
    if (wcRef.current) wcRef.current.theme = theme;
  }, [theme]);

  const showBanner = useCallback((kind: FlashKind, message: string) => {
    setBanner({ kind, message });
    window.setTimeout(() => setBanner(null), 5000);
  }, []);

  const bootstrap = useCallback(async () => {
    try {
      const me = await api.fetch<StandaloneSession>("/auth/me");
      csrfRef.current = me.csrfToken;
      setSession(me);
    } catch {
      csrfRef.current = "";
      setSession(null);
      const res = await api.fetch<{ items: PersonaItem[] }>("/auth/dev-personas").catch(() => ({ items: [] }));
      setPersonas(res.items ?? []);
    } finally {
      setBooting(false);
    }
  }, [api]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    const el = wcRef.current;
    if (!el || !session) return;
    el.apiBaseUrl = API_BASE_URL;
    el.csrfToken = session.csrfToken;
    el.theme = theme;
    const onNotify = (ev: Event) => {
      const detail = (ev as CustomEvent<{ kind: FlashKind; message: string }>).detail;
      if (detail) showBanner(detail.kind, detail.message);
    };
    el.addEventListener("srt-notify", onNotify);
    return () => el.removeEventListener("srt-notify", onNotify);
  }, [session, theme, showBanner]);

  const loginPersona = async (personaId: string) => {
    try {
      const me = await api.fetch<StandaloneSession>("/auth/dev-persona", {
        method: "POST",
        body: JSON.stringify({ personaId }),
      });
      csrfRef.current = me.csrfToken;
      setSession(me);
    } catch (err: any) {
      showBanner("err", err?.message || "Sign-in failed");
    }
  };

  const logout = async () => {
    try {
      await api.fetch("/auth/logout", { method: "POST" });
    } catch {
      // Clear client state even if session expired
    }
    csrfRef.current = "";
    setSession(null);
    await bootstrap();
  };

  if (booting) {
    return <div className="sa-login" style={{ color: "#cbd5e1" }}>Loading Org &amp; Entitlement Administration…</div>;
  }

  if (!session) {
    return (
      <div className="sa-login">
        <div className="sa-login-box">
          <div className="sa-eyebrow"><ShieldCheck size={12} /> Standalone Service Console</div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
            <div>
              <h1 style={{ margin: 0, fontSize: 22, letterSpacing: "-0.02em" }}>Org &amp; Entitlement Administration</h1>
              <div style={{ fontSize: 12.5, color: "var(--sa-muted)", marginTop: 4 }}>
                Isolated PDP console for <code style={{ fontFamily: "ui-monospace, monospace" }}>org-entitlement-service</code> · Shadow DOM Web Component
              </div>
            </div>
            <button
              type="button"
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              title="Toggle light/dark mode"
              style={{
                border: "1px solid var(--sa-border)", background: "var(--sa-surface)", color: "var(--sa-text)",
                width: 34, height: 34, borderRadius: 8, cursor: "pointer", display: "inline-flex", alignItems: "center", justifyContent: "center",
              }}
            >
              {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>
          {banner && <div className={`sa-banner sa-banner-${banner.kind}`} style={{ marginTop: 14 }}>{banner.message}</div>}
          {personas.length > 0 ? (
            <div className="sa-persona-grid">
              {personas.map((p) => (
                <button key={p.persona_id} className="sa-persona-card" onClick={() => void loginPersona(p.persona_id)}>
                  <span className="sa-avatar">{initialsOf(p.display_name)}</span>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 700, marginBottom: 2 }}>{p.display_name}</div>
                    <div style={{ fontSize: 11.5, color: "var(--sa-muted)" }}>{p.title || p.email}</div>
                  </div>
                </button>
              ))}
            </div>
          ) : (
            <div style={{ marginTop: 16, color: "var(--sa-muted)", fontSize: 13 }}>
              Dev persona sign-in is disabled in this environment. Authenticate via your configured OIDC provider.
            </div>
          )}
        </div>
      </div>
    );
  }

  const canManage = (session.permissions ?? []).includes("entitlement:org:manage");

  return (
    <div>
      <header className="sa-topbar">
        <div className="sa-brand">
          <span className="sa-brand-mark"><ShieldCheck size={17} /></span>
          <div>
            <div>Org &amp; Entitlement Administration</div>
            <div className="sa-sub">Standalone PDP Console · {session.orgUnit?.code || "PDP"}</div>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <button
            type="button"
            className="sa-btn sa-btn-icon"
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          >
            {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
          </button>
          <span className="sa-avatar">{initialsOf(session.displayName)}</span>
          <div style={{ textAlign: "right", fontSize: 12 }}>
            <div style={{ fontWeight: 600 }}>{session.displayName}</div>
            <div style={{ color: "#8ea0b8", fontSize: 11 }}>{session.email}</div>
          </div>
          <button className="sa-btn" onClick={() => void logout()}>
            <LogOut size={13} /> Sign out
          </button>
        </div>
      </header>
      <main className="sa-content">
        {banner && <div className={`sa-banner sa-banner-${banner.kind}`}>{banner.message}</div>}
        {canManage ? (
          <srt-org-entitlement-admin
            ref={wcRef}
            api-base-url={API_BASE_URL}
            theme={theme}
            sync-url="true"
            base-path={BASE_PREFIX ? `${BASE_PREFIX}/` : "/"}
          />
        ) : (
          <div className="sa-banner sa-banner-err">
            Your account ({session.email}) lacks the <code>entitlement:org:manage</code> permission required to administer org &amp; entitlement policy.
          </div>
        )}
      </main>
    </div>
  );
}

declare global {
  namespace JSX {
    interface IntrinsicElements {
      "srt-org-entitlement-admin": any;
    }
  }
}

const styleEl = document.createElement("style");
styleEl.textContent = SHELL_CSS;
document.head.appendChild(styleEl);

createRoot(document.getElementById("root")!).render(<StandaloneShell />);
