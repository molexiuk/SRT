import React, { useMemo, useState } from "react";
import {
  CheckCircle2,
  Download,
  Edit3,
  History,
  Link2,
  Lock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Unlock,
} from "lucide-react";
import type { ApiClient } from "../../api";
import { formatBytes, safeHttpUrl } from "../../fileTypes";
import type {
  DocumentRecord,
  DocumentType,
  FlashFn,
  LookupOption,
  UploadLinkRecord,
} from "../../types";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";

export interface DocumentFilters {
  requestId: string;
  documentType: string;
  scanStatus: string;
  verificationStatus: string;
  legalHold: "ALL" | "HELD" | "NOT_HELD";
  includeDeleted: boolean;
}

interface Props {
  api: ApiClient;
  flash: FlashFn;
  documents: DocumentRecord[];
  documentTypes: DocumentType[];
  sensitivityOptions: LookupOption[];
  filters: DocumentFilters;
  onFiltersChange: (next: DocumentFilters) => void;
  onRefresh: () => Promise<void>;
}

function scanBadgeClass(status: string): string {
  if (status === "CLEAN") return "badge-ok";
  if (status === "QUARANTINED" || status === "SCAN_FAILED") return "badge-err";
  if (status === "PENDING_SCAN" || status === "UPLOAD_INTENT") return "badge-warn";
  return "";
}

function verifyBadgeClass(status: string): string {
  if (status === "VERIFIED") return "badge-ok";
  if (status === "REJECTED") return "badge-err";
  if (status === "PENDING") return "badge-warn";
  return "";
}

export function DocumentsTab({
  api,
  flash,
  documents,
  documentTypes,
  sensitivityOptions,
  filters,
  onFiltersChange,
  onRefresh,
}: Props) {
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  // Versions modal
  const [versionsDoc, setVersionsDoc] = useState<DocumentRecord | null>(null);
  const [versions, setVersions] = useState<DocumentRecord[]>([]);

  // Verify modal
  const [verifyDoc, setVerifyDoc] = useState<DocumentRecord | null>(null);
  const [verifyDecision, setVerifyDecision] = useState<"VERIFIED" | "REJECTED">("VERIFIED");
  const [verifyChecks, setVerifyChecks] = useState<{ checkKey: string; label: string; passed: boolean; note: string }[]>([]);
  const [verifyRejectReason, setVerifyRejectReason] = useState("");

  // Legal hold modal
  const [holdDoc, setHoldDoc] = useState<DocumentRecord | null>(null);
  const [holdTarget, setHoldTarget] = useState<boolean>(true);
  const [holdReason, setHoldReason] = useState("");

  // Metadata edit modal
  const [metaDoc, setMetaDoc] = useState<DocumentRecord | null>(null);
  const [metaForm, setMetaForm] = useState({ sensitivityTier: "PUBLIC_INTERNAL", barrierTags: "", retentionUntil: "" });

  // Delete confirm modal
  const [deleteDoc, setDeleteDoc] = useState<DocumentRecord | null>(null);

  // Upload links modal
  const [showLinksModal, setShowLinksModal] = useState(false);
  const [linksRequestId, setLinksRequestId] = useState("");
  const [linksLoading, setLinksLoading] = useState(false);
  const [uploadLinks, setUploadLinks] = useState<UploadLinkRecord[]>([]);
  const [linksError, setLinksError] = useState<string | null>(null);

  const docTypeByCode = useMemo(
    () => new Map(documentTypes.map((dt) => [dt.code, dt])),
    [documentTypes],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return documents;
    return documents.filter((d) =>
      [d.fileName, d.documentType, d.requestId, d.id, d.sensitivityTier, d.sourceChannel]
        .filter(Boolean)
        .some((v) => v.toLowerCase().includes(q)),
    );
  }, [documents, search]);

  const handleDownload = async (doc: DocumentRecord) => {
    setBusyId(doc.id);
    try {
      const res = await api.fetch<{ downloadUrl: string }>(`/documents/${encodeURIComponent(doc.id)}/download-url`, {
        method: "POST",
      });
      const safe = safeHttpUrl(res.downloadUrl);
      if (!safe) throw new Error("Server returned an unsafe download URL.");
      window.open(safe, "_blank", "noopener,noreferrer");
    } catch (err: any) {
      flash("err", err?.message || "Failed to generate download URL.");
    } finally {
      setBusyId(null);
    }
  };

  const handleRescan = async (doc: DocumentRecord) => {
    setBusyId(doc.id);
    try {
      await api.fetch(`/documents/${encodeURIComponent(doc.id)}/rescan`, { method: "POST" });
      flash("ok", `Rescan queued for ${doc.fileName}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Rescan failed.");
    } finally {
      setBusyId(null);
    }
  };

  const openVersions = async (doc: DocumentRecord) => {
    setVersionsDoc(doc);
    setVersions([]);
    try {
      const res = await api.fetch<{ items: DocumentRecord[] }>(`/documents/${encodeURIComponent(doc.id)}/versions`);
      setVersions(res.items ?? []);
    } catch (err: any) {
      flash("err", err?.message || "Failed to load document versions.");
      setVersionsDoc(null);
    }
  };

  const openVerify = (doc: DocumentRecord) => {
    const dt = docTypeByCode.get(doc.documentType);
    const checks = (dt?.verificationChecklist ?? []).map((c) => ({
      checkKey: c.checkKey,
      label: c.label,
      passed: false,
      note: "",
    }));
    setVerifyDoc(doc);
    setVerifyDecision("VERIFIED");
    setVerifyChecks(checks);
    setVerifyRejectReason("");
  };

  const submitVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!verifyDoc) return;
    if (verifyDecision === "REJECTED" && !verifyRejectReason.trim()) {
      flash("warn", "Provide a rejection reason.");
      return;
    }
    try {
      await api.fetch(`/documents/${encodeURIComponent(verifyDoc.id)}/verify`, {
        method: "POST",
        body: JSON.stringify({
          decision: verifyDecision,
          checklistResults: verifyChecks.map((c) => ({
            checkKey: c.checkKey,
            label: c.label,
            passed: c.passed,
            ...(c.note.trim() ? { note: c.note.trim() } : {}),
          })),
          ...(verifyDecision === "REJECTED" ? { rejectionReason: verifyRejectReason.trim() } : {}),
        }),
      });
      flash("ok", `Document ${verifyDoc.fileName} marked ${verifyDecision}.`);
      setVerifyDoc(null);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Verification update failed.");
    }
  };

  const openLegalHold = (doc: DocumentRecord) => {
    setHoldDoc(doc);
    setHoldTarget(!doc.legalHold);
    setHoldReason("");
  };

  const submitLegalHold = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!holdDoc) return;
    try {
      await api.fetch(`/documents/${encodeURIComponent(holdDoc.id)}/legal-hold`, {
        method: "POST",
        body: JSON.stringify({
          legalHold: holdTarget,
          reason: holdReason.trim() || undefined,
        }),
      });
      flash("ok", holdTarget ? `Legal hold placed on ${holdDoc.fileName}.` : `Legal hold released from ${holdDoc.fileName}.`);
      setHoldDoc(null);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Legal hold update failed.");
    }
  };

  const openMetadata = (doc: DocumentRecord) => {
    setMetaDoc(doc);
    setMetaForm({
      sensitivityTier: doc.sensitivityTier || "PUBLIC_INTERNAL",
      barrierTags: (doc.barrierTags ?? []).join(", "),
      retentionUntil: doc.retentionUntil ? doc.retentionUntil.slice(0, 10) : "",
    });
  };

  const submitMetadata = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!metaDoc) return;
    const tags = metaForm.barrierTags
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      await api.fetch(`/documents/${encodeURIComponent(metaDoc.id)}`, {
        method: "PATCH",
        body: JSON.stringify({
          sensitivityTier: metaForm.sensitivityTier,
          barrierTags: tags,
          ...(metaForm.retentionUntil ? { retentionUntil: metaForm.retentionUntil } : {}),
        }),
      });
      flash("ok", `Governance metadata updated for ${metaDoc.fileName}.`);
      setMetaDoc(null);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Metadata update failed.");
    }
  };

  const confirmDelete = async () => {
    if (!deleteDoc) return;
    try {
      await api.fetch(`/documents/${encodeURIComponent(deleteDoc.id)}`, { method: "DELETE" });
      flash("ok", `Deleted ${deleteDoc.fileName}.`);
      setDeleteDoc(null);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Document deletion failed.");
    }
  };

  const loadUploadLinks = async (reqId: string) => {
    const trimmed = reqId.trim();
    if (!trimmed) {
      setLinksError("Enter a Request UUID to inspect upload links.");
      setUploadLinks([]);
      return;
    }
    setLinksLoading(true);
    setLinksError(null);
    try {
      const res = await api.fetch<{ items: UploadLinkRecord[] }>(
        `/documents/upload-links?requestId=${encodeURIComponent(trimmed)}`,
      );
      setUploadLinks(res.items ?? []);
    } catch (err: any) {
      setUploadLinks([]);
      setLinksError(err?.message || "Failed to load upload links.");
    } finally {
      setLinksLoading(false);
    }
  };

  const openLinksForRequest = (reqId = "") => {
    setLinksRequestId(reqId);
    setUploadLinks([]);
    setLinksError(null);
    setShowLinksModal(true);
    if (reqId) void loadUploadLinks(reqId);
  };

  const revokeLink = async (linkId: string) => {
    try {
      await api.fetch(`/upload-links/${encodeURIComponent(linkId)}/revoke`, { method: "POST" });
      flash("ok", "Upload link revoked.");
      await loadUploadLinks(linksRequestId);
    } catch (err: any) {
      flash("err", err?.message || "Failed to revoke upload link.");
    }
  };

  return (
    <>
      <div className="card">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <div>
            <h4 className="section-title">Documents &amp; Governance</h4>
            <div className="muted" style={{ fontSize: 12 }}>
              Scoped by <code>document-service</code> local projections and PDP rules — downloads, checklists, legal holds, retention, and upload links.
            </div>
          </div>
          <div className="row">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => openLinksForRequest(filters.requestId)}>
              <Link2 size={13} /> Upload Links
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void onRefresh()}>
              <RefreshCw size={13} /> Refresh
            </button>
          </div>
        </div>

        <SearchBar
          value={search}
          onChange={setSearch}
          placeholder="Search file name, type, request ID…"
        />

        <div className="toolbar" style={{ marginTop: -4 }}>
          <input
            className="input input-sm mono"
            style={{ maxWidth: 260 }}
            placeholder="Filter by Request UUID…"
            value={filters.requestId}
            onChange={(e) => onFiltersChange({ ...filters, requestId: e.target.value })}
          />
          <select
            className="input input-sm"
            style={{ maxWidth: 185 }}
            value={filters.documentType}
            onChange={(e) => onFiltersChange({ ...filters, documentType: e.target.value })}
          >
            <option value="">All doc types</option>
            {documentTypes.map((dt) => (
              <option key={dt.code} value={dt.code}>{dt.code}</option>
            ))}
          </select>
          <select
            className="input input-sm"
            style={{ maxWidth: 155 }}
            value={filters.scanStatus}
            onChange={(e) => onFiltersChange({ ...filters, scanStatus: e.target.value })}
          >
            <option value="">All scan states</option>
            {["UPLOAD_INTENT", "PENDING_SCAN", "CLEAN", "QUARANTINED", "SCAN_FAILED"].map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select
            className="input input-sm"
            style={{ maxWidth: 150 }}
            value={filters.verificationStatus}
            onChange={(e) => onFiltersChange({ ...filters, verificationStatus: e.target.value })}
          >
            <option value="">All verify states</option>
            {["PENDING", "VERIFIED", "REJECTED"].map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select
            className="input input-sm"
            style={{ maxWidth: 140 }}
            value={filters.legalHold}
            onChange={(e) => onFiltersChange({ ...filters, legalHold: e.target.value as DocumentFilters["legalHold"] })}
          >
            <option value="ALL">All holds</option>
            <option value="HELD">On Legal Hold</option>
            <option value="NOT_HELD">No Hold</option>
          </select>
          <label className="row" style={{ fontSize: 12, color: "var(--muted)", cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={filters.includeDeleted}
              onChange={(e) => onFiltersChange({ ...filters, includeDeleted: e.target.checked })}
            />
            Include deleted
          </label>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>File</th>
                <th>Type</th>
                <th>Request</th>
                <th>Ver</th>
                <th>Scan</th>
                <th>Verification</th>
                <th>Governance</th>
                <th>Retention</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((doc) => {
                const isDeleted = Boolean(doc.deletedAt);
                const canDownload = !isDeleted && doc.scanStatus === "CLEAN";
                const canRescan = !isDeleted && (doc.scanStatus === "SCAN_FAILED" || doc.scanStatus === "PENDING_SCAN");
                const canVerify = !isDeleted && doc.scanStatus === "CLEAN" && doc.verificationStatus === "PENDING";
                const canDelete = !isDeleted && !doc.legalHold && doc.verificationStatus !== "VERIFIED";
                return (
                  <tr key={doc.id} style={isDeleted ? { opacity: 0.65 } : undefined}>
                    <td>
                      <div style={{ fontWeight: 600, color: "var(--text)" }}>{doc.fileName}</div>
                      <div className="muted mono" style={{ fontSize: 11 }}>
                        {formatBytes(doc.sizeBytes)} · {doc.contentType} · {doc.sha256Hex.slice(0, 10)}…
                      </div>
                      {doc.quarantineReason && (
                        <div style={{ fontSize: 11, color: "var(--err-text)", marginTop: 2 }}>
                          Quarantine: {doc.quarantineReason}
                        </div>
                      )}
                      {isDeleted && (
                        <span className="badge badge-err" style={{ marginTop: 3 }}>Deleted</span>
                      )}
                    </td>
                    <td>
                      <span className="badge">{doc.documentType}</span>
                      <div className="muted" style={{ fontSize: 10.5, marginTop: 2 }}>{doc.sourceChannel}</div>
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      <div title={doc.requestId}>{doc.requestId.slice(0, 8)}…</div>
                      <button
                        type="button"
                        className="btn btn-ghost btn-xs"
                        style={{ marginTop: 3 }}
                        onClick={() => openLinksForRequest(doc.requestId)}
                        title="Inspect upload links for this request"
                      >
                        <Link2 size={11} /> Links
                      </button>
                    </td>
                    <td className="mono">v{doc.versionNumber}</td>
                    <td><span className={`badge ${scanBadgeClass(doc.scanStatus)}`}>{doc.scanStatus}</span></td>
                    <td>
                      <span className={`badge ${verifyBadgeClass(doc.verificationStatus)}`}>{doc.verificationStatus}</span>
                      {doc.rejectionReason && (
                        <div className="muted" style={{ fontSize: 10.5, maxWidth: 160, marginTop: 2 }}>{doc.rejectionReason}</div>
                      )}
                    </td>
                    <td>
                      <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>
                        <span className={`badge ${doc.sensitivityTier === "PII_SENSITIVE" || doc.sensitivityTier === "RESTRICTED_MNPI" ? "badge-warn" : ""}`}>
                          {doc.sensitivityTier}
                        </span>
                        {doc.legalHold && (
                          <span className="badge badge-err" title={doc.legalHoldReason || "Under Legal Hold"}>
                            <Lock size={10} /> HOLD
                          </span>
                        )}
                      </div>
                      {(doc.barrierTags ?? []).length > 0 && (
                        <div className="muted mono" style={{ fontSize: 10.5, marginTop: 2 }}>
                          {doc.barrierTags.join(", ")}
                        </div>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {doc.retentionUntil ? doc.retentionUntil.slice(0, 10) : "—"}
                    </td>
                    <td>
                      <div className="row" style={{ gap: 4, flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className="icon-btn"
                          title="Download"
                          disabled={!canDownload || busyId === doc.id}
                          onClick={() => void handleDownload(doc)}
                        >
                          <Download size={13} />
                        </button>
                        <button
                          type="button"
                          className="icon-btn"
                          title="Version history"
                          disabled={isDeleted}
                          onClick={() => void openVersions(doc)}
                        >
                          <History size={13} />
                        </button>
                        {canRescan && (
                          <button
                            type="button"
                            className="icon-btn"
                            title="Rescan"
                            disabled={busyId === doc.id}
                            onClick={() => void handleRescan(doc)}
                          >
                            <RefreshCw size={13} />
                          </button>
                        )}
                        {canVerify && (
                          <button
                            type="button"
                            className="btn btn-primary btn-xs"
                            title="Verify or reject"
                            onClick={() => openVerify(doc)}
                          >
                            <ShieldCheck size={12} /> Verify
                          </button>
                        )}
                        {!isDeleted && (
                          <>
                            <button
                              type="button"
                              className="icon-btn"
                              title={doc.legalHold ? "Release legal hold" : "Place legal hold"}
                              onClick={() => openLegalHold(doc)}
                            >
                              {doc.legalHold ? <Unlock size={13} /> : <Lock size={13} />}
                            </button>
                            <button
                              type="button"
                              className="icon-btn"
                              title="Edit governance metadata"
                              onClick={() => openMetadata(doc)}
                            >
                              <Edit3 size={13} />
                            </button>
                          </>
                        )}
                        {canDelete && (
                          <button
                            type="button"
                            className="icon-btn"
                            title="Delete unverified document"
                            onClick={() => setDeleteDoc(doc)}
                          >
                            <Trash2 size={13} />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={9} className="muted center" style={{ padding: 24 }}>
                    No documents match the current scope and filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Versions modal */}
      {versionsDoc && (
        <Modal
          wide
          title={`Version History — ${versionsDoc.documentType} (${versionsDoc.requestId.slice(0, 8)}…)`}
          onClose={() => setVersionsDoc(null)}
        >
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>Ver</th><th>File</th><th>Scan</th><th>Verification</th><th>SHA-256</th><th>Uploaded</th></tr>
              </thead>
              <tbody>
                {versions.map((v) => (
                  <tr key={v.id}>
                    <td className="mono"><strong>v{v.versionNumber}</strong></td>
                    <td>{v.fileName} <span className="muted">({formatBytes(v.sizeBytes)})</span></td>
                    <td><span className={`badge ${scanBadgeClass(v.scanStatus)}`}>{v.scanStatus}</span></td>
                    <td><span className={`badge ${verifyBadgeClass(v.verificationStatus)}`}>{v.verificationStatus}</span></td>
                    <td className="mono" style={{ fontSize: 11 }}>{v.sha256Hex.slice(0, 14)}…</td>
                    <td style={{ fontSize: 11.5 }}>{new Date(v.createdAt).toLocaleString()}</td>
                  </tr>
                ))}
                {versions.length === 0 && (
                  <tr><td colSpan={6} className="muted center" style={{ padding: 18 }}>Loading versions…</td></tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
            <button type="button" className="btn btn-ghost" onClick={() => setVersionsDoc(null)}>Close</button>
          </div>
        </Modal>
      )}

      {/* Verify / Reject modal */}
      {verifyDoc && (
        <Modal title={`Verify Document — ${verifyDoc.fileName}`} onClose={() => setVerifyDoc(null)}>
          <form onSubmit={submitVerify}>
            <div className="subtle-box">
              <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
                <span className="badge">{verifyDoc.documentType}</span>
                <span className="badge badge-info">v{verifyDoc.versionNumber}</span>
                <span className="badge badge-ok">{verifyDoc.scanStatus}</span>
              </div>
              <div className="muted mono" style={{ fontSize: 11, marginTop: 6 }}>
                SHA-256: {verifyDoc.sha256Hex}
              </div>
            </div>

            <div className="field">
              <label className="field-label">Decision</label>
              <div className="row">
                <button
                  type="button"
                  className={`btn btn-sm ${verifyDecision === "VERIFIED" ? "btn-primary" : "btn-ghost"}`}
                  onClick={() => setVerifyDecision("VERIFIED")}
                >
                  <CheckCircle2 size={13} /> Mark Verified
                </button>
                <button
                  type="button"
                  className={`btn btn-sm ${verifyDecision === "REJECTED" ? "btn-danger" : "btn-ghost"}`}
                  onClick={() => setVerifyDecision("REJECTED")}
                >
                  <ShieldAlert size={13} /> Reject Document
                </button>
              </div>
            </div>

            {verifyChecks.length > 0 && (
              <div className="field">
                <label className="field-label">
                  Verification Checklist {verifyDecision === "VERIFIED" && <span className="muted">(all items required)</span>}
                </label>
                <div className="check-list">
                  {verifyChecks.map((c, idx) => (
                    <label key={c.checkKey} className="check-item" style={{ cursor: "pointer" }}>
                      <input
                        type="checkbox"
                        checked={c.passed}
                        onChange={(e) => setVerifyChecks((prev) =>
                          prev.map((x, i) => (i === idx ? { ...x, passed: e.target.checked } : x)),
                        )}
                      />
                      <div>
                        <div style={{ fontWeight: 600 }}>{c.label}</div>
                        <div className="muted mono" style={{ fontSize: 10.5 }}>{c.checkKey}</div>
                      </div>
                    </label>
                  ))}
                </div>
              </div>
            )}

            {verifyDecision === "REJECTED" && (
              <div className="field">
                <label className="field-label">Rejection Reason <span className="req">*</span></label>
                <textarea
                  className="input"
                  rows={2}
                  required
                  value={verifyRejectReason}
                  onChange={(e) => setVerifyRejectReason(e.target.value)}
                  placeholder="Describe why this document cannot be accepted…"
                />
              </div>
            )}

            <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
              <button type="button" className="btn btn-ghost" onClick={() => setVerifyDoc(null)}>Cancel</button>
              <button type="submit" className={verifyDecision === "REJECTED" ? "btn btn-danger" : "btn btn-primary"}>
                {verifyDecision === "REJECTED" ? "Submit Rejection" : "Confirm Verified"}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Legal Hold modal */}
      {holdDoc && (
        <Modal
          title={holdTarget ? `Place Legal Hold — ${holdDoc.fileName}` : `Release Legal Hold — ${holdDoc.fileName}`}
          onClose={() => setHoldDoc(null)}
        >
          <form onSubmit={submitLegalHold}>
            {holdDoc.legalHold && (
              <div className="subtle-box">
                <div className="row" style={{ marginBottom: 4 }}>
                  <span className="badge badge-err"><Lock size={10} /> Currently Held</span>
                  {holdDoc.legalHoldAt && (
                    <span className="muted" style={{ fontSize: 11.5 }}>{new Date(holdDoc.legalHoldAt).toLocaleString()}</span>
                  )}
                </div>
                {holdDoc.legalHoldReason && (
                  <div style={{ fontSize: 12.5 }}><strong>Reason:</strong> {holdDoc.legalHoldReason}</div>
                )}
                {holdDoc.legalHoldByUserId && (
                  <div className="muted mono" style={{ fontSize: 11, marginTop: 3 }}>Placed by: {holdDoc.legalHoldByUserId}</div>
                )}
              </div>
            )}
            <div className="field">
              <label className="field-label">Reason / Matter Reference</label>
              <textarea
                className="input"
                rows={3}
                maxLength={500}
                value={holdReason}
                onChange={(e) => setHoldReason(e.target.value)}
                placeholder={holdTarget ? "Regulatory inquiry, litigation matter ID, audit freeze…" : "Approval / reason for releasing legal hold…"}
              />
            </div>
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
              <button type="button" className="btn btn-ghost" onClick={() => setHoldDoc(null)}>Cancel</button>
              <button type="submit" className={holdTarget ? "btn btn-danger" : "btn btn-primary"}>
                {holdTarget ? "Place Legal Hold" : "Release Legal Hold"}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Governance metadata edit modal */}
      {metaDoc && (
        <Modal title={`Edit Governance Metadata — ${metaDoc.fileName}`} onClose={() => setMetaDoc(null)}>
          <form onSubmit={submitMetadata}>
            <div className="field">
              <label className="field-label">Sensitivity Tier</label>
              <select
                className="input"
                value={metaForm.sensitivityTier}
                onChange={(e) => setMetaForm({ ...metaForm, sensitivityTier: e.target.value })}
              >
                {sensitivityOptions.map((opt) => (
                  <option key={opt.value} value={opt.value}>{opt.value} — {opt.label}</option>
                ))}
                {!sensitivityOptions.some((o) => o.value === metaForm.sensitivityTier) && (
                  <option value={metaForm.sensitivityTier}>{metaForm.sensitivityTier}</option>
                )}
              </select>
            </div>
            <div className="field">
              <label className="field-label">Information Barrier Tags (comma-separated)</label>
              <input
                className="input mono"
                value={metaForm.barrierTags}
                onChange={(e) => setMetaForm({ ...metaForm, barrierTags: e.target.value })}
                placeholder="MA_DEAL_ALPHA, RESTRICTED_DESK"
              />
            </div>
            <div className="field">
              <label className="field-label">Retention Until</label>
              <input
                className="input mono"
                type="date"
                value={metaForm.retentionUntil}
                onChange={(e) => setMetaForm({ ...metaForm, retentionUntil: e.target.value })}
              />
              {metaDoc.legalHold && (
                <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>
                  Note: retention date cannot be shortened while Legal Hold is active.
                </div>
              )}
            </div>
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
              <button type="button" className="btn btn-ghost" onClick={() => setMetaDoc(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Save Metadata</button>
            </div>
          </form>
        </Modal>
      )}

      {/* Delete confirm modal */}
      {deleteDoc && (
        <Modal title={`Delete Document — ${deleteDoc.fileName}`} onClose={() => setDeleteDoc(null)}>
          <div className="banner banner-warn">
            Soft-deletes this record and enqueues object cleanup in <code>document-service</code>. Verified documents and documents under legal hold are protected server-side.
          </div>
          <div className="muted mono" style={{ fontSize: 11.5, marginBottom: 14 }}>
            ID: {deleteDoc.id}
          </div>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn btn-ghost" onClick={() => setDeleteDoc(null)}>Cancel</button>
            <button type="button" className="btn btn-danger" onClick={() => void confirmDelete()}>Confirm Delete</button>
          </div>
        </Modal>
      )}

      {/* Upload links inspector & revoker modal */}
      {showLinksModal && (
        <Modal wide title="Client Upload Links" onClose={() => setShowLinksModal(false)}>
          <form
            className="toolbar"
            onSubmit={(e) => {
              e.preventDefault();
              void loadUploadLinks(linksRequestId);
            }}
          >
            <input
              className="input input-sm mono"
              style={{ flex: 1 }}
              placeholder="Request UUID…"
              value={linksRequestId}
              onChange={(e) => setLinksRequestId(e.target.value)}
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={linksLoading}>
              {linksLoading ? "Loading…" : "Inspect Links"}
            </button>
          </form>
          {linksError && <div className="banner banner-err">{linksError}</div>}
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>Label</th><th>Allowed Types</th><th>Usage</th><th>Recipient</th><th>Expires</th><th>Status</th><th>Action</th></tr>
              </thead>
              <tbody>
                {uploadLinks.map((lnk) => {
                  const active = !lnk.revoked && !lnk.expired && !lnk.consumed;
                  return (
                    <tr key={lnk.linkId}>
                      <td className="mono">{lnk.requestNumberLabel}</td>
                      <td style={{ fontSize: 11 }}>{lnk.allowedDocumentTypes.join(", ")}</td>
                      <td className="mono">{lnk.usedCount}/{lnk.maxFiles}</td>
                      <td>{lnk.recipientHint || "—"}</td>
                      <td style={{ fontSize: 11.5 }}>{new Date(lnk.expiresAt).toLocaleString()}</td>
                      <td>
                        <span className={`badge ${active ? "badge-ok" : lnk.revoked ? "badge-err" : "badge-warn"}`}>
                          {lnk.revoked ? "Revoked" : lnk.consumed ? "Consumed" : lnk.expired ? "Expired" : "Active"}
                        </span>
                      </td>
                      <td>
                        {!lnk.revoked && (
                          <button type="button" className="btn btn-ghost btn-xs" onClick={() => void revokeLink(lnk.linkId)}>
                            Revoke
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
                {uploadLinks.length === 0 && !linksLoading && (
                  <tr>
                    <td colSpan={7} className="muted center" style={{ padding: 18 }}>
                      Enter a Request UUID to view its one-time upload links.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
            <button type="button" className="btn btn-ghost" onClick={() => setShowLinksModal(false)}>Close</button>
          </div>
        </Modal>
      )}
    </>
  );
}
