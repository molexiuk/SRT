import { createRoot, type Root } from "react-dom/client";
import { createApiClient, type ApiClient } from "./api";
import { OrgAdminApp } from "./components/OrgAdminApp";
import stylesCss from "./styles.css?inline";
import { ORG_TABS, type FlashKind, type LookupOption, type OrgTab } from "./types";

const TAG_NAME = "srt-org-entitlement-admin";

function parseInitialTab(raw: string | null): OrgTab {
  if (raw && ORG_TABS.includes(raw as OrgTab)) return raw as OrgTab;
  return "hierarchy";
}

function parseCalendarOptions(raw: string | null): LookupOption[] {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item) => item && typeof item.value === "string")
      .map((item) => ({ value: item.value, label: typeof item.label === "string" ? item.label : item.value }));
  } catch {
    return [];
  }
}

export class SrtOrgEntitlementAdminElement extends HTMLElement {
  static get observedAttributes(): string[] {
    return ["api-base-url", "csrf-token", "initial-tab", "sync-url", "base-path", "calendar-options", "theme"];
  }

  private root: Root | null = null;
  private mountPoint: HTMLDivElement | null = null;
  private apiClient: ApiClient | null = null;
  private lastBaseUrl = "";
  private _csrfToken = "";
  private _calendarOptions: LookupOption[] | null = null;
  private _headers: Record<string, string> = {};

  get apiBaseUrl(): string {
    return this.getAttribute("api-base-url") ?? "/api/v1";
  }

  set apiBaseUrl(val: string) {
    this.setAttribute("api-base-url", val);
  }

  get csrfToken(): string {
    return this._csrfToken || this.getAttribute("csrf-token") || "";
  }

  set csrfToken(val: string) {
    this._csrfToken = val;
    this.renderApp();
  }

  get calendarOptions(): LookupOption[] {
    if (this._calendarOptions !== null) return this._calendarOptions;
    return parseCalendarOptions(this.getAttribute("calendar-options"));
  }

  set calendarOptions(val: LookupOption[]) {
    this._calendarOptions = val;
    this.renderApp();
  }

  get theme(): "light" | "dark" {
    return this.getAttribute("theme") === "dark" ? "dark" : "light";
  }

  set theme(val: "light" | "dark") {
    this.setAttribute("theme", val === "dark" ? "dark" : "light");
  }

  get headers(): Record<string, string> {
    return this._headers;
  }

  set headers(val: Record<string, string>) {
    this._headers = val ?? {};
    this.renderApp();
  }

  connectedCallback(): void {
    if (!this.shadowRoot) {
      const shadow = this.attachShadow({ mode: "open" });
      const styleEl = document.createElement("style");
      styleEl.textContent = stylesCss;
      this.mountPoint = document.createElement("div");
      shadow.appendChild(styleEl);
      shadow.appendChild(this.mountPoint);
    }
    if (!this.root && this.mountPoint) {
      this.root = createRoot(this.mountPoint);
    }
    this.renderApp();
  }

  attributeChangedCallback(): void {
    if (this.isConnected) {
      this.renderApp();
    }
  }

  disconnectedCallback(): void {
    this.root?.unmount();
    this.root = null;
  }

  private emitFlash = (kind: FlashKind, message: string): void => {
    this.dispatchEvent(
      new CustomEvent("srt-notify", {
        detail: { kind, message },
        bubbles: true,
        composed: true,
      }),
    );
  };

  private getClient(): ApiClient {
    const base = this.apiBaseUrl;
    if (!this.apiClient || this.lastBaseUrl !== base) {
      this.lastBaseUrl = base;
      this.apiClient = createApiClient({
        baseUrl: base,
        getCsrfToken: () => this.csrfToken,
        getHeaders: () => this._headers,
      });
    }
    return this.apiClient;
  }

  private renderApp(): void {
    if (!this.root) return;
    const initialTab = parseInitialTab(this.getAttribute("initial-tab"));
    const syncUrl = this.getAttribute("sync-url") === "true";
    const basePath = this.getAttribute("base-path") ?? "";
    this.root.render(
      <OrgAdminApp
        api={this.getClient()}
        flash={this.emitFlash}
        initialTab={initialTab}
        syncUrl={syncUrl}
        basePath={basePath}
        calendarOptions={this.calendarOptions}
      />,
    );
  }
}

export function defineOrgEntitlementAdminElement(): void {
  if (!customElements.get(TAG_NAME)) {
    customElements.define(TAG_NAME, SrtOrgEntitlementAdminElement);
  }
}

defineOrgEntitlementAdminElement();
