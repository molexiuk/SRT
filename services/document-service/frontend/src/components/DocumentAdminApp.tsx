import { useCallback, useEffect, useMemo, useState } from "react";
import { FileCheck2, FileCode2, FileText, Lock, ShieldCheck } from "lucide-react";
import type { ApiClient } from "../api";
import {
  DEFAULT_SENSITIVITY_TIERS,
  DOC_TABS,
  type DocTab,
  type DocumentRecord,
  type DocumentType,
  type FileFormatPolicy,
  type FlashFn,
  type LookupOption,
} from "../types";
import { DocumentsTab, type DocumentFilters } from "./tabs/DocumentsTab";
import { DocumentTypesTab } from "./tabs/DocumentTypesTab";
import { FileFormatsTab } from "./tabs/FileFormatsTab";

export interface DocumentAdminAppProps {
  api: ApiClient;
  flash: FlashFn;
  initialTab?: DocTab;
  syncUrl?: boolean;
  basePath?: string;
  sensitivityTiers?: LookupOption[];
}

function readTabFromUrl(fallback: DocTab): DocTab {
  const raw = new URLSearchParams(window.location.search).get("tab");
  if (raw && DOC_TABS.includes(raw as DocTab)) return raw as DocTab;
  return fallback;
}

function buildUrl(basePath: string, tab: DocTab): string {
  const cleanBase = basePath || window.location.pathname;
  return tab === "documents" ? cleanBase : `${cleanBase}?tab=${encodeURIComponent(tab)}`;
}

export function DocumentAdminApp({
  api,
  flash,
  initialTab = "documents",
  syncUrl = false,
  basePath = "",
  sensitivityTiers,
}: DocumentAdminAppProps) {
  const [tab, setTab] = useState<DocTab>(() => (syncUrl ? readTabFromUrl(initialTab) : initialTab));
  const [loading, setLoading] = useState(true);
  const [accessBanner, setAccessBanner] = useState<string | null>(null);

  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [documentTypes, setDocumentTypes] = useState<DocumentType[]>([]);
  const [fileFormats, setFileFormats] = useState<FileFormatPolicy[]>([]);
  const [filters, setFilters] = useState<DocumentFilters>({
    requestId: "",
    documentType: "",
    scanStatus: "",
    verificationStatus: "",
    legalHold: "ALL",
    includeDeleted: false,
  });

  const sensitivityOptions = useMemo(
    () => (sensitivityTiers && sensitivityTiers.length > 0 ? sensitivityTiers : DEFAULT_SENSITIVITY_TIERS),
    [sensitivityTiers],
  );

  const loadPolicies = useCallback(async () => {
    const [dtRes, fmtRes] = await Promise.all([
      api.fetch<{ items: DocumentType[] }>("/document-types?activeOnly=false"),
      api.fetch<{ items: FileFormatPolicy[] }>("/file-formats?enabledOnly=false"),
    ]);
    setDocumentTypes(dtRes.items ?? []);
    setFileFormats(fmtRes.items ?? []);
  }, [api]);

  const loadDocuments = useCallback(
    async (activeFilters: DocumentFilters) => {
      const qs = new URLSearchParams();
      if (activeFilters.requestId.trim()) qs.set("requestId", activeFilters.requestId.trim());
      if (activeFilters.documentType) qs.set("documentType", activeFilters.documentType);
      if (activeFilters.scanStatus) qs.set("scanStatus", activeFilters.scanStatus);
      if (activeFilters.verificationStatus) qs.set("verificationStatus", activeFilters.verificationStatus);
      if (activeFilters.legalHold === "HELD") qs.set("legalHold", "true");
      if (activeFilters.legalHold === "NOT_HELD") qs.set("legalHold", "false");
      if (activeFilters.includeDeleted) qs.set("includeDeleted", "true");
      qs.set("limit", "200");
      const suffix = qs.toString();
      const res = await api.fetch<{ items: DocumentRecord[] }>(`/documents${suffix ? `?${suffix}` : ""}`);
      setDocuments(res.items ?? []);
    },
    [api],
  );

  const loadAll = useCallback(
    async (nextFilters = filters) => {
      setLoading(true);
      setAccessBanner(null);
      try {
        const [, docOutcome] = await Promise.all([
          loadPolicies(),
          loadDocuments(nextFilters).then(
            () => ({ ok: true as const }),
            (err: any) => ({ ok: false as const, err }),
          ),
        ]);
        if (!docOutcome.ok) {
          if (docOutcome.err?.status === 403 || docOutcome.err?.status === 404) {
            setDocuments([]);
            setAccessBanner(docOutcome.err?.message || "Your account cannot list documents with these filters.");
          } else {
            flash("err", docOutcome.err?.message || "Failed loading documents.");
          }
        }
      } catch (err: any) {
        if (err?.status === 403) {
          setAccessBanner(err?.message || "Access denied by document-service policy.");
        } else {
          flash("err", err?.message || "Failed loading document governance data.");
        }
      } finally {
        setLoading(false);
      }
    },
    [filters, loadPolicies, loadDocuments, flash],
  );

  useEffect(() => {
    void loadAll(filters);
    // Initial load; filter updates trigger loadDocuments separately below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  const handleFiltersChange = useCallback(
    (next: DocumentFilters) => {
      setFilters(next);
      setAccessBanner(null);
      void loadDocuments(next).catch((err: any) => {
        if (err?.status === 403) {
          if (next.includeDeleted) {
            flash("warn", "Legal hold permission required to include deleted documents.");
            setFilters({ ...next, includeDeleted: false });
          } else {
            setAccessBanner(err?.message || "Access denied by document-service.");
          }
        } else {
          flash("err", err?.message || "Failed to filter documents.");
        }
      });
    },
    [loadDocuments, flash],
  );

  useEffect(() => {
    if (!syncUrl) return;
    const onPop = () => setTab(readTabFromUrl(initialTab));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [syncUrl, initialTab]);

  const switchTab = useCallback(
    (next: DocTab) => {
      setTab(next);
      if (syncUrl) {
        window.history.pushState({}, "", buildUrl(basePath, next));
      }
    },
    [syncUrl, basePath],
  );

  const cleanCount = useMemo(() => documents.filter((d) => d.scanStatus === "CLEAN").length, [documents]);
  const pendingVerifyCount = useMemo(
    () => documents.filter((d) => d.scanStatus === "CLEAN" && d.verificationStatus === "PENDING" && !d.deletedAt).length,
    [documents],
  );
  const heldCount = useMemo(() => documents.filter((d) => d.legalHold).length, [documents]);
  const enabledFormatsCount = useMemo(() => fileFormats.filter((f) => f.enabled).length, [fileFormats]);

  return (
    <div>
      {!loading && (
        <div className="kpi-grid">
          <button
            type="button"
            className={`kpi-card ${tab === "documents" ? "active" : ""}`}
            onClick={() => switchTab("documents")}
          >
            <div>
              <div className="kpi-label">Documents</div>
              <div className="kpi-value">{documents.length}</div>
            </div>
            <span className="kpi-icon kpi-icon-blue"><FileText size={16} /></span>
          </button>
          <button
            type="button"
            className="kpi-card"
            onClick={() => {
              switchTab("documents");
              handleFiltersChange({ ...filters, scanStatus: "CLEAN", verificationStatus: "PENDING" });
            }}
          >
            <div>
              <div className="kpi-label">Clean / Pending</div>
              <div className="kpi-value">{cleanCount} / {pendingVerifyCount}</div>
            </div>
            <span className={`kpi-icon ${pendingVerifyCount > 0 ? "kpi-icon-amber" : "kpi-icon-green"}`}>
              <ShieldCheck size={16} />
            </span>
          </button>
          <button
            type="button"
            className="kpi-card"
            onClick={() => {
              switchTab("documents");
              handleFiltersChange({ ...filters, legalHold: filters.legalHold === "HELD" ? "ALL" : "HELD" });
            }}
          >
            <div>
              <div className="kpi-label">Legal Hold</div>
              <div className="kpi-value">{heldCount}</div>
            </div>
            <span className={`kpi-icon ${heldCount > 0 ? "kpi-icon-red" : "kpi-icon-blue"}`}>
              <Lock size={16} />
            </span>
          </button>
          <button
            type="button"
            className={`kpi-card ${tab === "types" ? "active" : ""}`}
            onClick={() => switchTab("types")}
          >
            <div>
              <div className="kpi-label">Doc Types</div>
              <div className="kpi-value">{documentTypes.length}</div>
            </div>
            <span className="kpi-icon kpi-icon-blue"><FileCheck2 size={16} /></span>
          </button>
          <button
            type="button"
            className={`kpi-card ${tab === "formats" ? "active" : ""}`}
            onClick={() => switchTab("formats")}
          >
            <div>
              <div className="kpi-label">Enabled Formats</div>
              <div className="kpi-value">{enabledFormatsCount}</div>
            </div>
            <span className="kpi-icon kpi-icon-green"><FileCode2 size={16} /></span>
          </button>
        </div>
      )}

      <div className="tabs">
        <button type="button" className={`tab ${tab === "documents" ? "active" : ""}`} onClick={() => switchTab("documents")}>
          <FileText size={14} /> Documents ({documents.length})
        </button>
        <button type="button" className={`tab ${tab === "types" ? "active" : ""}`} onClick={() => switchTab("types")}>
          <FileCheck2 size={14} /> Document Types ({documentTypes.length})
        </button>
        <button type="button" className={`tab ${tab === "formats" ? "active" : ""}`} onClick={() => switchTab("formats")}>
          <FileCode2 size={14} /> File Formats ({enabledFormatsCount}/{fileFormats.length})
        </button>
      </div>

      {accessBanner && <div className="banner banner-warn">{accessBanner}</div>}
      {loading && <div className="card muted">Loading document governance console…</div>}

      {!loading && tab === "documents" && (
        <DocumentsTab
          api={api}
          flash={flash}
          documents={documents}
          documentTypes={documentTypes}
          sensitivityOptions={sensitivityOptions}
          filters={filters}
          onFiltersChange={handleFiltersChange}
          onRefresh={() => loadAll(filters)}
        />
      )}

      {!loading && tab === "types" && (
        <DocumentTypesTab
          api={api}
          flash={flash}
          documentTypes={documentTypes}
          fileFormats={fileFormats}
          sensitivityOptions={sensitivityOptions}
          onRefresh={() => loadAll(filters)}
        />
      )}

      {!loading && tab === "formats" && (
        <FileFormatsTab
          api={api}
          flash={flash}
          fileFormats={fileFormats}
          onRefresh={() => loadAll(filters)}
        />
      )}
    </div>
  );
}
