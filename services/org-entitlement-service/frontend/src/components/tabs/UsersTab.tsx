import React, { useMemo, useState } from "react";
import { Pencil, Plus, Search } from "lucide-react";
import type { ApiClient } from "../../api";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";
import type { FlashFn, OrgUnit, OrgUser } from "../../types";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  onRefresh: () => Promise<void>;
  onInspectUser: (userId: string) => void;
  users: OrgUser[];
  orgUnits: OrgUnit[];
  indentedOrgs: (OrgUnit & { depth: number })[];
}

export function UsersTab({ api, flash, onRefresh, onInspectUser, users, orgUnits, indentedOrgs }: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [showCreate, setShowCreate] = useState(false);
  const [userForm, setUserForm] = useState({ displayName: "", email: "", employeeId: "", primaryOrgUnitId: "" });
  const [editing, setEditing] = useState<OrgUser | null>(null);
  const [editForm, setEditForm] = useState({ displayName: "", email: "", employeeId: "", primaryOrgUnitId: "", active: true });

  const submitNew = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await api.fetch<OrgUser>("/users", {
        method: "POST",
        body: JSON.stringify({
          displayName: userForm.displayName,
          email: userForm.email,
          employeeId: userForm.employeeId || null,
          primaryOrgUnitId: userForm.primaryOrgUnitId || orgUnits[0]?.id,
        }),
      });
      setShowCreate(false);
      setUserForm({ displayName: "", email: "", employeeId: "", primaryOrgUnitId: "" });
      flash("ok", `Created user ${created.displayName} (${created.email}).`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEdit = (u: OrgUser) => {
    setEditing(u);
    setEditForm({
      displayName: u.displayName || "",
      email: u.email || "",
      employeeId: u.employeeId || "",
      primaryOrgUnitId: u.orgUnitId || "",
      active: Boolean(u.active),
    });
  };

  const submitEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    try {
      const updated = await api.fetch<OrgUser>(`/users/${editing.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          displayName: editForm.displayName,
          email: editForm.email,
          employeeId: editForm.employeeId || null,
          primaryOrgUnitId: editForm.primaryOrgUnitId,
          active: editForm.active,
        }),
      });
      setEditing(null);
      flash("ok", `Updated ${updated.displayName} (policy epoch ${updated.policyEpoch}).`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleActive = async (u: OrgUser) => {
    try {
      const updated = await api.fetch<OrgUser>(`/users/${u.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !u.active }),
      });
      flash("ok", `${updated.displayName} marked ${updated.active ? "active" : "inactive"}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const filteredUsers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return users.filter((u) => {
      if (statusFilter === "ACTIVE" && !u.active) return false;
      if (statusFilter === "INACTIVE" && u.active) return false;
      if (!q) return true;
      return (
        u.displayName.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        (u.employeeId ?? "").toLowerCase().includes(q) ||
        (u.orgUnitCode ?? "").toLowerCase().includes(q) ||
        (u.roleCodes ?? []).some((rc) => rc.toLowerCase().includes(q))
      );
    });
  }, [users, search, statusFilter]);

  return (
    <div className="card">
      <div className="row-between" style={{ marginBottom: 12 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 15 }}>Directory Users</h3>
          <div className="muted" style={{ fontSize: 12 }}>
            Edits increment the user&apos;s <span className="mono">policyEpoch</span> and invalidate their PDP Redis cache immediately.
          </div>
        </div>
        <button
          className="btn btn-primary btn-sm"
          onClick={() => {
            setUserForm({ displayName: "", email: "", employeeId: "", primaryOrgUnitId: orgUnits[0]?.id || "" });
            setShowCreate(true);
          }}
        >
          <Plus size={14} /> New User
        </button>
      </div>
      <SearchBar
        value={search}
        onChange={setSearch}
        placeholder="Filter by name, email, employee ID, org, role…"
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
              <th>Name</th><th>Email</th><th>Employee ID</th><th>Org Unit</th><th>Roles</th><th>Epoch</th><th>Status</th><th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filteredUsers.map((u) => (
              <tr key={u.id}>
                <td><strong>{u.displayName}</strong></td>
                <td className="mono">{u.email}</td>
                <td className="mono">{u.employeeId || "—"}</td>
                <td className="mono">{u.orgUnitCode}</td>
                <td>
                  <div className="row" style={{ gap: 4, flexWrap: "wrap" }}>
                    {(u.roleCodes ?? []).length > 0
                      ? u.roleCodes!.map((rc) => <span key={rc} className="badge badge-info">{rc}</span>)
                      : <span className="muted" style={{ fontSize: 11 }}>No roles</span>}
                  </div>
                </td>
                <td className="mono">{u.policyEpoch}</td>
                <td><span className={`badge ${u.active ? "badge-ok" : "badge-err"}`}>{u.active ? "ACTIVE" : "INACTIVE"}</span></td>
                <td>
                  <div className="row" style={{ gap: 4 }}>
                    <button className="btn btn-ghost btn-sm" onClick={() => onInspectUser(u.id)} title="Inspect effective permissions">
                      <Search size={12} /> Inspect
                    </button>
                    <button className="btn btn-ghost btn-sm" onClick={() => openEdit(u)}>
                      <Pencil size={12} /> Edit
                    </button>
                    <button className="btn btn-ghost btn-sm" onClick={() => void toggleActive(u)}>
                      {u.active ? "Deactivate" : "Activate"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
            {users.length === 0 && (
              <tr><td colSpan={8} className="muted center" style={{ padding: 20 }}>No users found.</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {showCreate && (
        <Modal title="New Directory User" onClose={() => setShowCreate(false)}>
          <form onSubmit={submitNew}>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Display Name *</label>
              <input className="input" required value={userForm.displayName} onChange={(e) => setUserForm({ ...userForm, displayName: e.target.value })} placeholder="Jordan Patel" />
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Email *</label>
              <input className="input" type="email" required value={userForm.email} onChange={(e) => setUserForm({ ...userForm, email: e.target.value })} placeholder="jordan.patel@bank.example" />
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 14 }}>
              <div>
                <label className="field-label">Employee ID</label>
                <input className="input" value={userForm.employeeId} onChange={(e) => setUserForm({ ...userForm, employeeId: e.target.value })} placeholder="EMP-1042" />
              </div>
              <div>
                <label className="field-label">Primary Org Unit *</label>
                <select className="input" required value={userForm.primaryOrgUnitId || orgUnits[0]?.id || ""} onChange={(e) => setUserForm({ ...userForm, primaryOrgUnitId: e.target.value })}>
                  {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                </select>
              </div>
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-ghost" onClick={() => setShowCreate(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Create User</button>
            </div>
          </form>
        </Modal>
      )}

      {editing && (
        <Modal title="Edit User" onClose={() => setEditing(null)}>
          <form onSubmit={submitEdit}>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Display Name *</label>
              <input className="input" required value={editForm.displayName} onChange={(e) => setEditForm({ ...editForm, displayName: e.target.value })} />
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Email *</label>
              <input className="input" type="email" required value={editForm.email} onChange={(e) => setEditForm({ ...editForm, email: e.target.value })} />
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Employee ID</label>
                <input className="input" value={editForm.employeeId} onChange={(e) => setEditForm({ ...editForm, employeeId: e.target.value })} />
              </div>
              <div>
                <label className="field-label">Primary Org Unit *</label>
                <select className="input" required value={editForm.primaryOrgUnitId} onChange={(e) => setEditForm({ ...editForm, primaryOrgUnitId: e.target.value })}>
                  {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                </select>
              </div>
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
