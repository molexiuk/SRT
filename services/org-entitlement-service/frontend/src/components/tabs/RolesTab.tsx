import React, { useEffect, useMemo, useState } from "react";
import { Plus, Save, Trash2 } from "lucide-react";
import type { ApiClient } from "../../api";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";
import type { FlashFn, OrgUnit, OrgUser, Role, RoleAssignment } from "../../types";
import { groupPermissions } from "../../utils";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  onRefresh: () => Promise<void>;
  roles: Role[];
  availablePerms: string[];
  assignments: RoleAssignment[];
  users: OrgUser[];
  indentedOrgs: (OrgUnit & { depth: number })[];
  legalEntities: OrgUnit[];
}

export function RolesTab({
  api, flash, onRefresh, roles, availablePerms, assignments, users, indentedOrgs, legalEntities,
}: Props) {
  const [roleSearch, setRoleSearch] = useState("");
  const [selectedRoleId, setSelectedRoleId] = useState<string>(roles[0]?.id ?? "");
  const [editingName, setEditingName] = useState(roles[0]?.name ?? "");
  const [editingPerms, setEditingPerms] = useState<string[]>(roles[0]?.permissions ?? []);
  const [showCreate, setShowCreate] = useState(false);
  const [newRoleForm, setNewRoleForm] = useState({ code: "", name: "" });
  const [assignForm, setAssignForm] = useState({
    userId: users[0]?.id ?? "",
    roleId: roles[0]?.id ?? "",
    scopeOrgUnitId: indentedOrgs[0]?.id ?? "",
    scopeLevel: "EXACT",
    allowedLegalEntities: [] as string[],
  });

  const groupedPerms = useMemo(() => groupPermissions(availablePerms), [availablePerms]);
  const selectedRole = roles.find((r) => r.id === selectedRoleId) ?? null;

  useEffect(() => {
    const chosen = selectedRoleId ? roles.find((r) => r.id === selectedRoleId) : roles[0];
    if (chosen) {
      setSelectedRoleId(chosen.id);
      setEditingName(chosen.name);
      setEditingPerms(chosen.permissions ?? []);
    } else {
      setSelectedRoleId("");
    }
  }, [roles, selectedRoleId]);

  useEffect(() => {
    setAssignForm((f) => ({
      ...f,
      userId: f.userId || users[0]?.id || "",
      roleId: f.roleId || roles[0]?.id || "",
      scopeOrgUnitId: f.scopeOrgUnitId || indentedOrgs[0]?.id || "",
    }));
  }, [users, roles, indentedOrgs]);

  const pickRole = (r: Role) => {
    setSelectedRoleId(r.id);
    setEditingName(r.name);
    setEditingPerms(r.permissions ?? []);
  };

  const togglePerm = (perm: string) => {
    setEditingPerms((prev) => (prev.includes(perm) ? prev.filter((x) => x !== perm) : [...prev, perm]));
  };

  const saveRole = async () => {
    if (!selectedRole) return;
    try {
      await api.fetch(`/roles/${selectedRole.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: editingName, permissions: editingPerms }),
      });
      flash("ok", `Saved role ${selectedRole.code} and invalidated PDP cache.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitNew = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await api.fetch<Role>("/roles", {
        method: "POST",
        body: JSON.stringify({ code: newRoleForm.code, name: newRoleForm.name, permissions: [] }),
      });
      setShowCreate(false);
      setNewRoleForm({ code: "", name: "" });
      pickRole(created);
      flash("ok", `Created role ${created.code}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const deleteRole = async (r: Role) => {
    try {
      await api.fetch(`/roles/${r.id}`, { method: "DELETE" });
      flash("ok", `Deleted role ${r.code}.`);
      setSelectedRoleId("");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const addAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.fetch("/role-assignments", {
        method: "POST",
        body: JSON.stringify({
          ...assignForm,
          scopeOrgUnitId: assignForm.scopeOrgUnitId || null,
          allowedLegalEntities: assignForm.allowedLegalEntities,
        }),
      });
      setAssignForm((f) => ({ ...f, allowedLegalEntities: [] }));
      flash("ok", "Role assigned and user policy epoch bumped.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleLe = (leId: string) => {
    setAssignForm((f) => ({
      ...f,
      allowedLegalEntities: f.allowedLegalEntities.includes(leId)
        ? f.allowedLegalEntities.filter((x) => x !== leId)
        : [...f.allowedLegalEntities, leId],
    }));
  };

  const revokeAssignment = async (id: string) => {
    try {
      await api.fetch(`/role-assignments/${id}`, { method: "DELETE" });
      flash("ok", "Role assignment revoked.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const filteredRoles = useMemo(() => {
    const q = roleSearch.trim().toLowerCase();
    if (!q) return roles;
    return roles.filter((r) => r.name.toLowerCase().includes(q) || r.code.toLowerCase().includes(q));
  }, [roles, roleSearch]);

  return (
    <>
      <div className="split">
        <div className="card">
          <div className="row-between" style={{ marginBottom: 10 }}>
            <h4 className="section-title" style={{ margin: 0 }}>Roles</h4>
            <button className="btn btn-primary btn-sm" onClick={() => setShowCreate(true)}>
              <Plus size={14} /> New Role
            </button>
          </div>
          <SearchBar value={roleSearch} onChange={setRoleSearch} placeholder="Filter roles…" />
          {filteredRoles.map((r) => (
            <div
              key={r.id}
              className="task-item row-between"
              style={{ borderLeft: r.id === selectedRoleId ? "3px solid #0b66c3" : "3px solid transparent" }}
              onClick={() => pickRole(r)}
            >
              <div>
                <strong>{r.name}</strong>
                <div className="muted mono" style={{ fontSize: 11 }}>{r.code}</div>
              </div>
              <span className="badge">{r.permissions.length} perms</span>
            </div>
          ))}
        </div>

        <div className="card">
          {selectedRole && (
            <>
              <div className="row-between" style={{ marginBottom: 10 }}>
                <div style={{ flex: 1, marginRight: 12 }}>
                  <label className="field-label">Role Name (<span className="mono">{selectedRole.code}</span>)</label>
                  <input className="input input-sm" value={editingName} onChange={(e) => setEditingName(e.target.value)} />
                </div>
                <div className="row" style={{ gap: 6, marginTop: 18 }}>
                  <button className="btn btn-primary btn-sm" onClick={() => void saveRole()}>
                    <Save size={13} /> Save Role
                  </button>
                  <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void deleteRole(selectedRole)} title="Delete unused role">
                    <Trash2 size={13} /> Delete
                  </button>
                </div>
              </div>
              <div className="form-grid cols-2">
                {groupedPerms.map(([grp, perms]) => (
                  <div key={grp} className="perm-group">
                    <div className="perm-group-title">{grp}</div>
                    {perms.map((p) => (
                      <label key={p} className="row" style={{ fontSize: 12, marginBottom: 4, cursor: "pointer" }}>
                        <input type="checkbox" checked={editingPerms.includes(p)} onChange={() => togglePerm(p)} />
                        <span className="mono">{p}</span>
                      </label>
                    ))}
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>

      <div className="card">
        <h4 className="section-title" style={{ marginTop: 0 }}>Role Assignments</h4>
        <form className="row" style={{ marginBottom: 12, flexWrap: "wrap" }} onSubmit={addAssignment}>
          <select className="input input-sm" style={{ maxWidth: 230 }} value={assignForm.userId} onChange={(e) => setAssignForm({ ...assignForm, userId: e.target.value })}>
            {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
          </select>
          <select className="input input-sm" style={{ maxWidth: 220 }} value={assignForm.roleId} onChange={(e) => setAssignForm({ ...assignForm, roleId: e.target.value })}>
            {roles.map((r) => <option key={r.id} value={r.id}>{r.code}</option>)}
          </select>
          <select className="input input-sm" style={{ maxWidth: 220 }} value={assignForm.scopeOrgUnitId} onChange={(e) => setAssignForm({ ...assignForm, scopeOrgUnitId: e.target.value })}>
            {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
          </select>
          <select className="input input-sm" style={{ maxWidth: 120 }} value={assignForm.scopeLevel} onChange={(e) => setAssignForm({ ...assignForm, scopeLevel: e.target.value })}>
            {["EXACT", "SUBTREE", "SELF"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <button type="submit" className="btn btn-primary btn-sm"><Plus size={13} /> Assign</button>
        </form>
        {legalEntities.length > 0 && (
          <div className="row" style={{ gap: 10, flexWrap: "wrap", marginBottom: 12, fontSize: 12 }}>
            <span className="muted">Restrict to Legal Entities (leave unchecked for all):</span>
            {legalEntities.map((le) => (
              <label key={le.id} className="row" style={{ gap: 4, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={assignForm.allowedLegalEntities.includes(le.id)}
                  onChange={() => toggleLe(le.id)}
                />
                <span className="mono">{le.code}</span>
              </label>
            ))}
          </div>
        )}
        <table className="data-table">
          <thead><tr><th>User</th><th>Role</th><th>Org Scope</th><th>Level</th><th>Legal Entities</th><th></th></tr></thead>
          <tbody>
            {assignments.map((a) => (
              <tr key={a.id}>
                <td><strong>{a.displayName}</strong><div className="muted" style={{ fontSize: 11 }}>{a.email}</div></td>
                <td className="mono">{a.roleCode}</td>
                <td className="mono">{a.scopeOrgCode || "—"}</td>
                <td><span className="badge badge-info">{a.scopeLevel}</span></td>
                <td>
                  {(a.allowedLegalEntityCodes ?? []).length > 0
                    ? a.allowedLegalEntityCodes!.map((c) => <span key={c} className="badge" style={{ marginRight: 3 }}>{c}</span>)
                    : <span className="muted" style={{ fontSize: 11 }}>All LEs</span>}
                </td>
                <td style={{ textAlign: "right" }}>
                  <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revokeAssignment(a.id)}>
                    <Trash2 size={13} /> Revoke
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showCreate && (
        <Modal title="New Custom Role" onClose={() => setShowCreate(false)}>
          <form onSubmit={submitNew}>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Role Code *</label>
              <input className="input" required value={newRoleForm.code} onChange={(e) => setNewRoleForm({ ...newRoleForm, code: e.target.value })} placeholder="RISK_VIEWER" />
            </div>
            <div style={{ marginBottom: 14 }}>
              <label className="field-label">Role Name *</label>
              <input className="input" required value={newRoleForm.name} onChange={(e) => setNewRoleForm({ ...newRoleForm, name: e.target.value })} placeholder="Risk Surveillance Viewer" />
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-ghost" onClick={() => setShowCreate(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Create Role</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
