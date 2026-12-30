import { createRoot, type Root } from "react-dom/client";
import { createApiClient, type ApiClient } from "./api";
import { DocumentAdminApp } from "./components/DocumentAdminApp";
import stylesCss from "./styles.css?inline";
import { DOC_TABS, type DocTab, type FlashKind, type LookupOption } from "./types";

const TAG_NAME = "srt-document-admin";

function parseInitialTab(raw: string | null): DocTab {
  if (raw && DOC_TABS.includes(raw as DocTab)) return raw as DocTab;
  return "documents";
}

function parseSensitivityTiers(raw: string | null): LookupOption[] | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return null;
    const out: LookupOption[] = [];
    for (const item of parsed) {
      if (typeof item === "string" && item.trim()) {
        out.push({ value: item, label: item });
      } else if (item && typeof item.value === "string") {
        out.push({ value: item.value, label: typeof item.label === "string" ? item.label : item.value });
      }
    }
    return out.length > 0 ? out : null;
  } catch {
    return null;
  }
}

export class SrtDocumentAdminElement extends HTMLElement {
  static get observedAttributes(): string[] {
    return ["api-base-url", "csrf-token", "initial-tab", "sync-url", "base-path", "theme", "sensitivity-tiers"];
  }

  private root: Root | null = null;
  private mountPoint: HTMLDivElement | null = null;
  private apiClient: ApiClient | null = null;
  private lastBaseUrl = "";
  private _csrfToken = "";
  private _sensitivityTiers: LookupOption[] | null = null;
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

  get sensitivityTiers(): LookupOption[] | undefined {
    if (this._sensitivityTiers !== null) return this._sensitivityTiers;
    return parseSensitivityTiers(this.getAttribute("sensitivity-tiers")) ?? undefined;
  }

  set sensitivityTiers(val: LookupOption[] | string[] | undefined) {
    if (!val || val.length === 0) {
      this._sensitivityTiers = null;
    } else {
      this._sensitivityTiers = val.map((item) =>
        typeof item === "string" ? { value: item, label: item } : item,
      );
    }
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
      <DocumentAdminApp
        api={this.getClient()}
        flash={this.emitFlash}
        initialTab={initialTab}
        syncUrl={syncUrl}
        basePath={basePath}
        sensitivityTiers={this.sensitivityTiers}
      />,
    );
  }
}

export function defineDocumentAdminElement(): void {
  if (!customElements.get(TAG_NAME)) {
    customElements.define(TAG_NAME, SrtDocumentAdminElement);
  }
}

defineDocumentAdminElement();
