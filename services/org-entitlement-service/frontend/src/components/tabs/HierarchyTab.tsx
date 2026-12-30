import React, { useMemo, useState } from "react";
import { Pencil, Plus } from "lucide-react";
import type { ApiClient } from "../../api";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";
import { NODE_TYPES, type FlashFn, type OrgUnit } from "../../types";
import { formatTags, parseTags } from "../../utils";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  onRefresh: () => Promise<void>;
  indentedOrgs: (OrgUnit & { depth: number })[];
  legalEntities: OrgUnit[];
}

export function HierarchyTab({ api, flash, onRefresh, indentedOrgs, legalEntities }: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [showCreate, setShowCreate] = useState(false);
  const [orgForm, setOrgForm] = useState({
    code: "", name: "", nodeType: "TEAM", parentId: "", legalEntityId: "",
    regionCode: "EMEA", timezone: "Europe/London", defaultBarrierTags: "",
  });
  const [editing, setEditing] = useState<OrgUnit | null>(null);
  const [editForm, setEditForm] = useState({
    name: "", parentId: "", legalEntityId: "", regionCode: "",
    timezone: "UTC", defaultBarrierTags: "", active: true,
  });

  const submitNew = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.fetch("/org-units", {
        method: "POST",
        body: JSON.stringify({
          code: orgForm.code,
          name: orgForm.name,
          nodeType: orgForm.nodeType,
          parentId: orgForm.parentId || null,
          legalEntityId: orgForm.legalEntityId || null,
          regionCode: orgForm.regionCode || null,
          timezone: orgForm.timezone || "UTC",
          defaultBarrierTags: parseTags(orgForm.defaultBarrierTags),
        }),
      });
      setShowCreate(false);
      setOrgForm({
        code: "", name: "", nodeType: "TEAM", parentId: "", legalEntityId: "",
        regionCode: "EMEA", timezone: "Europe/London", defaultBarrierTags: "",
      });
      flash("ok", "Org unit created and closure table rebuilt.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEdit = (ou: OrgUnit) => {
    setEditing(ou);
    setEditForm({
      name: ou.name || "",
      parentId: ou.parentId || "",
      legalEntityId: ou.legalEntityId || "",
      regionCode: ou.regionCode || "",
      timezone: ou.timezone || "UTC",
      defaultBarrierTags: formatTags(ou.defaultBarrierTags),
      active: Boolean(ou.active),
    });
  };

  const submitEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    try {
      await api.fetch(`/org-units/${editing.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editForm.name,
          parentId: editForm.parentId || null,
          legalEntityId: editForm.legalEntityId || null,
          regionCode: editForm.regionCode || null,
          timezone: editForm.timezone || "UTC",
          defaultBarrierTags: parseTags(editForm.defaultBarrierTags),
          active: editForm.active,
        }),
      });
      setEditing(null);
      flash("ok", `Updated org unit ${editing.code}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleActive = async (ou: OrgUnit) => {
    try {
      await api.fetch(`/org-units/${ou.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !ou.active }),
      });
      flash("ok", `${ou.code} marked ${!ou.active ? "active" : "inactive"}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const filteredOrgs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return indentedOrgs.filter((ou) => {
      if (statusFilter === "ACTIVE" && !ou.active) return false;
      if (statusFilter === "INACTIVE" && ou.active) return false;
      if (!q) return true;
      return (
        ou.name.toLowerCase().includes(q) ||
        ou.code.toLowerCase().includes(q) ||
        ou.nodeType.toLowerCase().includes(q) ||
        (ou.regionCode ?? "").toLowerCase().includes(q) ||
        (ou.legalEntityCode ?? "").toLowerCase().includes(q)
      );
    });
  }, [indentedOrgs, search, statusFilter]);

  return (
    <div className="card">
      <div className="row-between" style={{ marginBottom: 12 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 15 }}>Organization Hierarchy (Closure-Backed)</h3>
          <div className="muted" style={{ fontSize: 12 }}>
            Changes automatically rebuild <span className="mono">org_unit_closure</span> and invalidate PDP Redis caches.
          </div>
        </div>
        <button className="btn btn-primary btn-sm" onClick={() => setShowCreate(true)}>
          <Plus size={14} /> New Org Unit
        </button>
      </div>
      <SearchBar
        value={search}
        onChange={setSearch}
        placeholder="Filter by name, code, type, region…"
        statusFilter={statusFilter}
        onStatusChange={setStatusFilter}
        statusOptions={[
          { value: "ALL", label: "All Statuses" },
          { value: "ACTIVE", label: "Active Only" },
          { value: "INACTIVE", label: "Inactive Only" },
        ]}
      />
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th><th>Code</th><th>Type</th><th>Legal Entity</th><th>Region</th><th>Barriers</th><th>Timezone</th><th>Status</th><th>Action</th>
            </tr>
          </thead>
          <tbody>
            {filteredOrgs.map((ou) => (
              <tr key={ou.id}>
                <td>
                  <span style={{ paddingLeft: ou.depth * 18 }}>
                    {ou.depth > 0 ? "└ " : ""}
                    <strong>{ou.name}</strong>
                  </span>
                </td>
                <td className="mono">{ou.code}</td>
                <td><span className="badge badge-info">{ou.nodeType}</span></td>
                <td className="mono" style={{ fontSize: 11 }}>{ou.legalEntityCode || "—"}</td>
                <td>{ou.regionCode || "—"}</td>
                <td>
                  {(ou.defaultBarrierTags ?? []).length > 0
                    ? ou.defaultBarrierTags!.map((b) => (
                        <span key={b} className="badge badge-warn" style={{ marginRight: 3 }}>{b}</span>
                      ))
                    : <span className="muted">—</span>}
                </td>
                <td className="mono">{ou.timezone}</td>
                <td>
                  <span className={`badge ${ou.active ? "badge-ok" : "badge-err"}`}>
                    {ou.active ? "ACTIVE" : "INACTIVE"}
                  </span>
                </td>
                <td>
                  <div className="row" style={{ gap: 4 }}>
                    <button className="btn btn-ghost btn-sm" onClick={() => openEdit(ou)}>
                      <Pencil size={12} /> Edit
                    </button>
                    <button className="btn btn-ghost btn-sm" onClick={() => void toggleActive(ou)}>
                      {ou.active ? "Deactivate" : "Activate"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showCreate && (
        <Modal title="New Organization Unit" onClose={() => setShowCreate(false)}>
          <form onSubmit={submitNew}>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Code *</label>
                <input className="input" required value={orgForm.code} onChange={(e) => setOrgForm({ ...orgForm, code: e.target.value })} placeholder="APAC_BO_SSI" />
              </div>
              <div>
                <label className="field-label">Node Type</label>
                <select className="input" value={orgForm.nodeType} onChange={(e) => setOrgForm({ ...orgForm, nodeType: e.target.value })}>
                  {NODE_TYPES.map((nt) => <option key={nt} value={nt}>{nt}</option>)}
                </select>
              </div>
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Name *</label>
              <input className="input" required value={orgForm.name} onChange={(e) => setOrgForm({ ...orgForm, name: e.target.value })} placeholder="APAC BO SSI Team" />
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Parent Org Unit</label>
                <select className="input" value={orgForm.parentId} onChange={(e) => setOrgForm({ ...orgForm, parentId: e.target.value })}>
                  <option value="">(Root)</option>
                  {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                </select>
              </div>
              <div>
                <label className="field-label">Legal Entity</label>
                <select className="input" value={orgForm.legalEntityId} onChange={(e) => setOrgForm({ ...orgForm, legalEntityId: e.target.value })}>
                  <option value="">(Auto / None)</option>
                  {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code} — {le.name}</option>)}
                </select>
              </div>
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Region</label>
                <input className="input" value={orgForm.regionCode} onChange={(e) => setOrgForm({ ...orgForm, regionCode: e.target.value })} />
              </div>
              <div>
                <label className="field-label">Timezone</label>
                <input className="input" value={orgForm.timezone} onChange={(e) => setOrgForm({ ...orgForm, timezone: e.target.value })} />
              </div>
            </div>
            <div style={{ marginBottom: 14 }}>
              <label className="field-label">Default Barrier Tags (comma-sep.)</label>
              <input className="input mono" placeholder="MNPI_DEAL_TEAM" value={orgForm.defaultBarrierTags} onChange={(e) => setOrgForm({ ...orgForm, defaultBarrierTags: e.target.value })} />
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-ghost" onClick={() => setShowCreate(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Create Org Unit</button>
            </div>
          </form>
        </Modal>
      )}

      {editing && (
        <Modal title={<>Edit Org Unit (<span className="mono">{editing.code}</span>)</>} onClose={() => setEditing(null)}>
          <form onSubmit={submitEdit}>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Name *</label>
              <input className="input" required value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} />
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Parent Org Unit</label>
                <select className="input" value={editForm.parentId} onChange={(e) => setEditForm({ ...editForm, parentId: e.target.value })}>
                  <option value="">(Root)</option>
                  {indentedOrgs.filter((o) => o.id !== editing.id).map((o) => (
                    <option key={o.id} value={o.id}>{o.code} — {o.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="field-label">Legal Entity</label>
                <select className="input" value={editForm.legalEntityId} onChange={(e) => setEditForm({ ...editForm, legalEntityId: e.target.value })}>
                  <option value="">(None)</option>
                  {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code} — {le.name}</option>)}
                </select>
              </div>
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Region</label>
                <input className="input" value={editForm.regionCode} onChange={(e) => setEditForm({ ...editForm, regionCode: e.target.value })} />
              </div>
              <div>
                <label className="field-label">Timezone</label>
                <input className="input" value={editForm.timezone} onChange={(e) => setEditForm({ ...editForm, timezone: e.target.value })} />
              </div>
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Default Barrier Tags (comma-sep.)</label>
              <input className="input mono" placeholder="MNPI_DEAL_TEAM" value={editForm.defaultBarrierTags} onChange={(e) => setEditForm({ ...editForm, defaultBarrierTags: e.target.value })} />
            </div>
            <label className="row" style={{ fontSize: 13, marginBottom: 14, cursor: "pointer" }}>
              <input type="checkbox" checked={editForm.active} onChange={(e) => setEditForm({ ...editForm, active: e.target.checked })} /> Active
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-ghost" onClick={() => setEditing(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Save Changes</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
