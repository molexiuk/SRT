import React, { useMemo, useState } from "react";
import { Edit3, Plus, Trash2 } from "lucide-react";
import type { ApiClient } from "../../api";
import { formatMimeLabels } from "../../fileTypes";
import type {
  DocumentType,
  FileFormatPolicy,
  FlashFn,
  LookupOption,
  VerificationCheckDef,
} from "../../types";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  documentTypes: DocumentType[];
  fileFormats: FileFormatPolicy[];
  sensitivityOptions: LookupOption[];
  onRefresh: () => Promise<void>;
}

interface DocTypeForm {
  code: string;
  label: string;
  description: string;
  category: string;
  allowedMimeTypes: string[];
  maxSizeMb: number;
  defaultRetentionDays: number;
  defaultSensitivityTier: string;
  verificationChecklist: VerificationCheckDef[];
  active: boolean;
}

export function DocumentTypesTab({
  api,
  flash,
  documentTypes,
  fileFormats,
  sensitivityOptions,
  onRefresh,
}: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");

  const [showModal, setShowModal] = useState(false);
  const [editingCode, setEditingCode] = useState<string | null>(null);
  const [form, setForm] = useState<DocTypeForm>({
    code: "",
    label: "",
    description: "",
    category: "GENERAL",
    allowedMimeTypes: [],
    maxSizeMb: 20,
    defaultRetentionDays: 2555,
    defaultSensitivityTier: "CONFIDENTIAL",
    verificationChecklist: [],
    active: true,
  });

  const categories = useMemo(
    () => [...new Set(documentTypes.map((d) => d.category).filter(Boolean))].sort(),
    [documentTypes],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return documentTypes.filter((dt) => {
      if (statusFilter === "ACTIVE" && !dt.active) return false;
      if (statusFilter === "INACTIVE" && dt.active) return false;
      if (categoryFilter !== "ALL" && dt.category !== categoryFilter) return false;
      if (!q) return true;
      return [dt.code, dt.label, dt.description, dt.category]
        .filter(Boolean)
        .some((v) => v.toLowerCase().includes(q));
    });
  }, [documentTypes, search, statusFilter, categoryFilter]);

  const openModal = (dt?: DocumentType) => {
    if (dt) {
      setEditingCode(dt.code);
      setForm({
        code: dt.code,
        label: dt.label,
        description: dt.description ?? "",
        category: dt.category ?? "GENERAL",
        allowedMimeTypes: [...(dt.allowedMimeTypes ?? [])],
        maxSizeMb: Math.max(1, Math.round((dt.maxSizeBytes ?? 20 * 1024 * 1024) / (1024 * 1024))),
        defaultRetentionDays: dt.defaultRetentionDays ?? 2555,
        defaultSensitivityTier: dt.defaultSensitivityTier ?? "CONFIDENTIAL",
        verificationChecklist: (dt.verificationChecklist ?? []).map((c) => ({ ...c })),
        active: Boolean(dt.active),
      });
    } else {
      setEditingCode(null);
      setForm({
        code: "",
        label: "",
        description: "",
        category: "GENERAL",
        allowedMimeTypes: fileFormats.filter((f) => f.enabled).map((f) => f.mimeType),
        maxSizeMb: 20,
        defaultRetentionDays: 2555,
        defaultSensitivityTier: "CONFIDENTIAL",
        verificationChecklist: [],
        active: true,
      });
    }
    setShowModal(true);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload = {
      code: form.code,
      label: form.label,
      description: form.description,
      category: form.category,
      allowedMimeTypes: form.allowedMimeTypes,
      maxSizeBytes: Number(form.maxSizeMb) * 1024 * 1024,
      defaultRetentionDays: Number(form.defaultRetentionDays),
      defaultSensitivityTier: form.defaultSensitivityTier,
      verificationChecklist: form.verificationChecklist.filter((c) => c.checkKey.trim() && c.label.trim()),
      active: form.active,
    };
    try {
      if (editingCode) {
        await api.fetch(`/document-types/${encodeURIComponent(editingCode)}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        flash("ok", `Updated document type ${editingCode}.`);
      } else {
        await api.fetch("/document-types", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        flash("ok", `Created document type ${form.code.toUpperCase()}.`);
      }
      setShowModal(false);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Failed to save document type.");
    }
  };

  const toggleActive = async (dt: DocumentType) => {
    try {
      await api.fetch(`/document-types/${encodeURIComponent(dt.code)}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !dt.active }),
      });
      flash("ok", `${dt.code} ${dt.active ? "deactivated" : "activated"}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err?.message || "Failed to update document type status.");
    }
  };

  return (
    <>
      <div className="card">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <div>
            <h4 className="section-title">Document Types Registry</h4>
            <div className="muted" style={{ fontSize: 12 }}>
              Canonical types owned by <code>document-service</code> — enforces MIME types, max file size, retention, sensitivity, and default verification checklists.
            </div>
          </div>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => openModal()}>
            <Plus size={14} /> New Document Type
          </button>
        </div>

        <SearchBar
          value={search}
          onChange={setSearch}
          placeholder="Search code, label, category…"
          categoryFilter={categoryFilter}
          onCategoryChange={setCategoryFilter}
          categoryOptions={categories}
          statusFilter={statusFilter}
          onStatusChange={setStatusFilter}
          statusOptions={[
            { value: "ALL", label: "All statuses" },
            { value: "ACTIVE", label: "Active" },
            { value: "INACTIVE", label: "Inactive" },
          ]}
        />

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Code</th>
                <th>Label</th>
                <th>Category</th>
                <th>Allowed Types</th>
                <th>Max Size</th>
                <th>Retention</th>
                <th>Sensitivity</th>
                <th>Checklist</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((dt) => (
                <tr key={dt.code}>
                  <td className="mono" style={{ fontWeight: 600 }}>{dt.code}</td>
                  <td>
                    <div style={{ color: "var(--text)", fontWeight: 500 }}>{dt.label}</div>
                    {dt.description && <div className="muted" style={{ fontSize: 11 }}>{dt.description}</div>}
                  </td>
                  <td><span className="badge">{dt.category}</span></td>
                  <td style={{ fontSize: 11 }}>{formatMimeLabels(dt.allowedMimeTypes ?? [], fileFormats)}</td>
                  <td className="mono">{Math.round((dt.maxSizeBytes ?? 0) / (1024 * 1024))} MB</td>
                  <td className="mono">{dt.defaultRetentionDays}d</td>
                  <td>
                    <span className={`badge ${dt.defaultSensitivityTier === "PII_SENSITIVE" || dt.defaultSensitivityTier === "RESTRICTED_MNPI" ? "badge-warn" : ""}`}>
                      {dt.defaultSensitivityTier}
                    </span>
                  </td>
                  <td className="mono">{(dt.verificationChecklist ?? []).length}</td>
                  <td><span className={`badge ${dt.active ? "badge-ok" : "badge-err"}`}>{dt.active ? "Active" : "Inactive"}</span></td>
                  <td>
                    <div className="row" style={{ gap: 4 }}>
                      <button type="button" className="icon-btn" title="Edit" onClick={() => openModal(dt)}>
                        <Edit3 size={12} />
                      </button>
                      <button type="button" className="btn btn-ghost btn-xs" onClick={() => void toggleActive(dt)}>
                        {dt.active ? "Disable" : "Enable"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={10} className="muted center" style={{ padding: 24 }}>
                    No document types match your filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {showModal && (
        <Modal
          title={editingCode ? `Edit Document Type ${editingCode}` : "New Document Type"}
          onClose={() => setShowModal(false)}
        >
          <form onSubmit={save}>
            {!editingCode && (
              <div className="field">
                <label className="field-label">Code (UPPER_SNAKE_CASE) <span className="req">*</span></label>
                <input
                  className="input mono"
                  required
                  pattern="^[A-Z0-9_]{2,64}$"
                  placeholder="POWER_OF_ATTORNEY"
                  value={form.code}
                  onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
                />
              </div>
            )}
            <div className="form-grid cols-2">
              <div className="field">
                <label className="field-label">Label <span className="req">*</span></label>
                <input className="input" required value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
              </div>
              <div className="field">
                <label className="field-label">Category</label>
                <input className="input mono" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value.toUpperCase() })} />
              </div>
            </div>
            <div className="field">
              <label className="field-label">Description</label>
              <textarea className="input" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </div>
            <div className="form-grid cols-3">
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
              <div className="field">
                <label className="field-label">Retention (days)</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={36500}
                  value={form.defaultRetentionDays}
                  onChange={(e) => setForm({ ...form, defaultRetentionDays: Number(e.target.value) })}
                />
              </div>
              <div className="field">
                <label className="field-label">Sensitivity</label>
                <select
                  className="input"
                  value={form.defaultSensitivityTier}
                  onChange={(e) => setForm({ ...form, defaultSensitivityTier: e.target.value })}
                >
                  {sensitivityOptions.map((t) => (
                    <option key={t.value} value={t.value}>{t.value} — {t.label}</option>
                  ))}
                  {!sensitivityOptions.some((t) => t.value === form.defaultSensitivityTier) && (
                    <option value={form.defaultSensitivityTier}>{form.defaultSensitivityTier}</option>
                  )}
                </select>
              </div>
            </div>
            <div className="field">
              <div className="row-between" style={{ marginBottom: 4 }}>
                <label className="field-label" style={{ margin: 0 }}>Allowed File Types</label>
                <button
                  type="button"
                  className="btn btn-ghost btn-xs"
                  onClick={() => setForm({ ...form, allowedMimeTypes: fileFormats.filter((f) => f.enabled).map((f) => f.mimeType) })}
                >
                  Select All
                </button>
              </div>
              <div className="row" style={{ flexWrap: "wrap", gap: 10 }}>
                {fileFormats
                  .filter((f) => f.enabled || form.allowedMimeTypes.includes(f.mimeType))
                  .map((m) => {
                    const checked = form.allowedMimeTypes.includes(m.mimeType);
                    return (
                      <label key={m.mimeType} className="row" style={{ fontSize: 12 }} title={m.mimeType}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() =>
                            setForm({
                              ...form,
                              allowedMimeTypes: checked
                                ? form.allowedMimeTypes.filter((x) => x !== m.mimeType)
                                : [...form.allowedMimeTypes, m.mimeType],
                            })
                          }
                        />
                        {m.label}
                      </label>
                    );
                  })}
              </div>
            </div>
            <div className="field">
              <div className="row-between" style={{ marginBottom: 4 }}>
                <label className="field-label" style={{ margin: 0 }}>Default Verification Checklist</label>
                <button
                  type="button"
                  className="btn btn-ghost btn-xs"
                  onClick={() =>
                    setForm({
                      ...form,
                      verificationChecklist: [
                        ...form.verificationChecklist,
                        { checkKey: `check_${form.verificationChecklist.length + 1}`, label: "" },
                      ],
                    })
                  }
                >
                  <Plus size={11} /> Add Check
                </button>
              </div>
              {form.verificationChecklist.map((c, idx) => (
                <div key={idx} className="row" style={{ gap: 6, marginBottom: 4 }}>
                  <input
                    className="input input-sm mono"
                    style={{ maxWidth: 160 }}
                    placeholder="check_key"
                    value={c.checkKey}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        verificationChecklist: form.verificationChecklist.map((x, i) =>
                          i === idx ? { ...x, checkKey: e.target.value } : x,
                        ),
                      })
                    }
                  />
                  <input
                    className="input input-sm"
                    placeholder="Verification instruction…"
                    value={c.label}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        verificationChecklist: form.verificationChecklist.map((x, i) =>
                          i === idx ? { ...x, label: e.target.value } : x,
                        ),
                      })
                    }
                  />
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() =>
                      setForm({
                        ...form,
                        verificationChecklist: form.verificationChecklist.filter((_, i) => i !== idx),
                      })
                    }
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              ))}
            </div>
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
              <button type="button" className="btn btn-ghost" onClick={() => setShowModal(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">{editingCode ? "Save Changes" : "Create Document Type"}</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
