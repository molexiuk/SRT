import React, { useEffect, useState } from "react";
import { CheckCircle2, Lock, ShieldAlert, Upload } from "lucide-react";
import { apiFetch, sha256Hex } from "../api/client";
import { buildAcceptAttr, FileFormatPolicy, formatMimeLabels } from "../utils/fileTypes";

interface PromptInfo {
  referenceNumber: string;
  allowedDocumentTypes: string[];
  remainingUploads: number;
  maxFileSizeBytes: number;
  allowedContentTypes: string[];
  allowedFileFormats?: FileFormatPolicy[];
  expiresAt: string;
}

export const ClientUploadPage: React.FC<{ token: string }> = ({ token }) => {
  const [info, setInfo] = useState<PromptInfo | null>(null);
  const [error, setError] = useState("");
  const [docType, setDocType] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [doneMsg, setDoneMsg] = useState("");

  useEffect(() => {
    apiFetch<PromptInfo>(`/public-upload/${encodeURIComponent(token)}`)
      .then((res) => {
        setInfo(res);
        setDocType(res.allowedDocumentTypes[0] ?? "");
      })
      .catch((e) => setError(e.message));
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !docType) return;
    if (file.size === 0) {
      setError("Cannot upload an empty (0-byte) file.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const hash = await sha256Hex(file);
      const intent = await apiFetch<{ documentId: string; uploadUrl: string; requiredHeaders: Record<string, string> }>(
        `/public-upload/${encodeURIComponent(token)}/intent`,
        {
          method: "POST",
          body: JSON.stringify({
            documentType: docType,
            fileName: file.name,
            contentType: file.type || "",
            sizeBytes: file.size,
            sha256Hex: hash,
          }),
        },
      );
      const putResp = await fetch(intent.uploadUrl, {
        method: "PUT",
        headers: intent.requiredHeaders,
        body: file,
      });
      if (!putResp.ok) throw new Error("Direct storage upload failed.");
      const complete = await apiFetch<{ message: string }>(`/public-upload/${encodeURIComponent(token)}/complete`, {
        method: "POST",
        body: JSON.stringify({ documentId: intent.documentId }),
      });
      setDoneMsg(complete.message);
    } catch (err: any) {
      setError(err.message || "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="upload-page">
      <div className="upload-card">
        <div className="row" style={{ marginBottom: 12 }}>
          <Lock size={20} color="#0b66c3" />
          <h2 style={{ margin: 0, fontSize: 18 }}>Secure One-Time Document Upload</h2>
        </div>
        {doneMsg ? (
          <div className="banner banner-ok">
            <CheckCircle2 size={18} />
            <div>{doneMsg}</div>
          </div>
        ) : error && !info ? (
          <div className="banner banner-err">
            <ShieldAlert size={18} />
            <div>{error}</div>
          </div>
        ) : info ? (
          <form onSubmit={handleSubmit}>
            <p className="muted">
              Reference: <strong className="mono">{info.referenceNumber}</strong> · Remaining uploads:{" "}
              <strong>{info.remainingUploads}</strong> · Expires: {new Date(info.expiresAt).toLocaleString()}
            </p>
            <div className="field" style={{ marginBottom: 12 }}>
              <label className="field-label">Requested Document Type</label>
              <select className="input" value={docType} onChange={(e) => setDocType(e.target.value)}>
                {info.allowedDocumentTypes.map((dt) => (
                  <option key={dt} value={dt}>{dt}</option>
                ))}
              </select>
            </div>
            <div className="field" style={{ marginBottom: 14 }}>
              <label className="field-label">
                Select File ({info.allowedFileFormats?.length ? formatMimeLabels(info.allowedContentTypes, info.allowedFileFormats) : "Allowed formats"} — max {Math.round(info.maxFileSizeBytes / (1024 * 1024))} MB)
              </label>
              <input
                className="input"
                type="file"
                accept={buildAcceptAttr(info.allowedContentTypes, info.allowedFileFormats ?? [])}
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </div>
            {error && <div className="banner banner-err">{error}</div>}
            <button type="submit" className="btn btn-primary" disabled={!file || busy}>
              <Upload size={14} /> {busy ? "Uploading securely…" : "Upload Document"}
            </button>
          </form>
        ) : (
          <p className="muted">Verifying secure link…</p>
        )}
      </div>
    </div>
  );
};
