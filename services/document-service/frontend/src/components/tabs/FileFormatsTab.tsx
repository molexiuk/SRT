import React, { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import type { ApiClient } from "../../api";
import type { FileFormatPolicy, FlashFn } from "../../types";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  fileFormats: FileFormatPolicy[];
  onRefresh: () => Promise<void>;
}

export function FileFormatsTab({ api, flash, fileFormats, onRefresh }: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [showModal, setShowModal] = useState(false);
  const [form, setForm] = useState({
    mimeType: "",
    label: "",
    category: "OFFICE",
    extensions: "",
    validatorKind: "TEXT",
    maxSizeMb: 50,
  });

  const categories = useMemo(
    () => [...new Set(fileFormats.map((f) => f.category).filter(Boolean))].sort(),
    [fileFormats],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return fileFormats.filter((f) => {
      if (statusFilter === "ENABLED" && !f.enabled) return false;
      if (statusFilter === "DISABLED" && f.enabled) return false;
      if (categoryFilter !== "ALL" && f.category !== categoryFilter) return false;
      if (!q) return true;
      return [f.label, f.mimeType, f.category, f.validatorKind, ...(f.extensions ?? [])]
        .filter(Boolean)
        .some((v) => v.toLowerCase().includes(q));
    });
  }, [fileFormats, search, statusFilter, categoryFilter]);

  const toggleFormat = async (fmt: FileFormatPolicy) => {
    try {
      await api.fetch(`/file-formats?mimeType=${encodeURIComponent(fmt.mimeType)}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !fmt.enabled }),
      });
      flash("ok", `${fmt.label} (${fmt.mimeType}) ${fmt.enabled ? "disabled" : "enabled"}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Failed to update file format policy.");
    }
  };

  const saveNewFormat = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.fetch("/file-formats", {
        method: "POST",
        body: JSON.stringify({
          mimeType: form.mimeType.trim().toLowerCase(),
          label: form.label.trim().toUpperCase(),
          category: form.category,
          extensions: form.extensions
            .split(",")
            .map((s) => s.trim().toLowerCase().replace(/^\./, ""))
            .filter(Boolean),
          validatorKind: form.validatorKind,
          maxSizeBytes: Number(form.maxSizeMb) * 1024 * 1024,
          enabled: true,
        }),
      });
      setShowModal(false);
      setForm({ mimeType: "", label: "", category: "OFFICE", extensions: "", validatorKind: "TEXT", maxSizeMb: 50 });
      flash("ok", "File format policy added to document-service.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Failed to create file format policy.");
    }
  };

  return (
    <>
      <div className="card">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <div>
            <h4 className="section-title">
              Global Allowed File Formats ({fileFormats.filter((f) => f.enabled).length} enabled)
            </h4>
            <div className="muted" style={{ fontSize: 12 }}>
              Centralized upload policy in <code>document-service</code> — drives MIME normalization, magic-byte inspection, and all frontend file pickers.
            </div>
          </div>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowModal(true)}>
            <Plus size={14} /> Add File Format
          </button>
        </div>

        <SearchBar
          value={search}
          onChange={setSearch}
          placeholder="Search MIME, label, extension, validator…"
          categoryFilter={categoryFilter}
          onCategoryChange={setCategoryFilter}
          categoryOptions={categories}
          statusFilter={statusFilter}
          onStatusChange={setStatusFilter}
          statusOptions={[
            { value: "ALL", label: "All statuses" },
            { value: "ENABLED", label: "Enabled" },
            { value: "DISABLED", label: "Disabled" },
          ]}
        />

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Label</th>
                <th>MIME Type</th>
                <th>Category</th>
                <th>Extensions</th>
                <th>Validator</th>
                <th>Max Size</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((f) => (
                <tr key={f.mimeType}>
                  <td><strong>{f.label}</strong></td>
                  <td className="mono" style={{ fontSize: 11.5 }}>{f.mimeType}</td>
                  <td><span className="badge">{f.category}</span></td>
                  <td className="mono" style={{ fontSize: 11.5 }}>
                    {(f.extensions ?? []).map((e) => `.${e}`).join(", ")}
                  </td>
                  <td><span className="badge badge-info">{f.validatorKind}</span></td>
                  <td className="mono">{Math.round((f.maxSizeBytes ?? 0) / (1024 * 1024))} MB</td>
                  <td>
                    <span className={`badge ${f.enabled ? "badge-ok" : "badge-err"}`}>
                      {f.enabled ? "Enabled" : "Disabled"}
                    </span>
                  </td>
                  <td>
                    <button type="button" className="btn btn-ghost btn-xs" onClick={() => void toggleFormat(f)}>
                      {f.enabled ? "Disable" : "Enable"}
                    </button>
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={8} className="muted center" style={{ padding: 24 }}>
                    No file formats match your filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {showModal && (
        <Modal title="Add Allowed File Format" onClose={() => setShowModal(false)}>
          <form onSubmit={saveNewFormat}>
            <div className="field">
              <label className="field-label">MIME Type <span className="req">*</span></label>
              <input
                className="input mono"
                required
                placeholder="application/vnd.ms-outlook"
                value={form.mimeType}
                onChange={(e) => setForm({ ...form, mimeType: e.target.value })}
              />
            </div>
            <div className="form-grid cols-2">
              <div className="field">
                <label className="field-label">Short Label <span className="req">*</span></label>
                <input
                  className="input mono"
                  required
                  placeholder="MSG"
                  value={form.label}
                  onChange={(e) => setForm({ ...form, label: e.target.value.toUpperCase() })}
                />
              </div>
              <div className="field">
                <label className="field-label">Category</label>
                <select className="input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                  {["DOCUMENT", "IMAGE", "TEXT", "OFFICE", "OPENDOCUMENT"].map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="form-grid cols-3">
              <div className="field">
                <label className="field-label">Extensions</label>
                <input
                  className="input mono"
                  placeholder="msg, eml"
                  value={form.extensions}
                  onChange={(e) => setForm({ ...form, extensions: e.target.value })}
                />
              </div>
              <div className="field">
                <label className="field-label">Magic-Byte Validator</label>
                <select className="input" value={form.validatorKind} onChange={(e) => setForm({ ...form, validatorKind: e.target.value })}>
                  {["PDF", "PNG", "JPEG", "ZIP", "OLE2", "RTF", "TEXT"].map((v) => (
                    <option key={v} value={v}>{v}</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label className="field-label">Max Size (MB)</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={50}
                  value={form.maxSizeMb}
                  onChange={(e) => setForm({ ...form, maxSizeMb: Number(e.target.value) })}
                />
              </div>
            </div>
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
              <button type="button" className="btn btn-ghost" onClick={() => setShowModal(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Save Format</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
