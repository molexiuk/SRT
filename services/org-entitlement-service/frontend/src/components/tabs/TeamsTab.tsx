import React, { useEffect, useMemo, useState } from "react";
import { Pencil, Plus, Trash2, UserPlus } from "lucide-react";
import type { ApiClient } from "../../api";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";
import type { FlashFn, OrgUnit, OrgUser, Team } from "../../types";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  onRefresh: () => Promise<void>;
  teams: Team[];
  users: OrgUser[];
  orgUnits: OrgUnit[];
  indentedOrgs: (OrgUnit & { depth: number })[];
}

export function TeamsTab({ api, flash, onRefresh, teams, users, orgUnits, indentedOrgs }: Props) {
  const [search, setSearch] = useState("");
  const [selectedTeamId, setSelectedTeamId] = useState<string>(teams[0]?.id ?? "");
  const [showCreate, setShowCreate] = useState(false);
  const [teamForm, setTeamForm] = useState({ code: "", name: "", orgUnitId: "", managerUserId: "" });
  const [editing, setEditing] = useState<Team | null>(null);
  const [editForm, setEditForm] = useState({ name: "", orgUnitId: "", managerUserId: "", active: true });
  const [memberForm, setMemberForm] = useState({ userId: users[0]?.id ?? "", memberRole: "MEMBER", isPrimary: false });

  useEffect(() => {
    setSelectedTeamId((prev) => (prev && teams.some((t) => t.id === prev) ? prev : teams[0]?.id ?? ""));
  }, [teams]);

  useEffect(() => {
    setMemberForm((f) => ({ ...f, userId: f.userId || users[0]?.id || "" }));
  }, [users]);

  const selectedTeam = teams.find((t) => t.id === selectedTeamId) ?? null;

  const submitNew = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await api.fetch<Team>("/teams", {
        method: "POST",
        body: JSON.stringify({
          code: teamForm.code,
          name: teamForm.name,
          orgUnitId: teamForm.orgUnitId || orgUnits[0]?.id,
          managerUserId: teamForm.managerUserId || null,
        }),
      });
      setShowCreate(false);
      setTeamForm({ code: "", name: "", orgUnitId: "", managerUserId: "" });
      setSelectedTeamId(created.id);
      flash("ok", `Created team ${created.code}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEdit = (t: Team) => {
    setEditing(t);
    setEditForm({
      name: t.name || "",
      orgUnitId: t.orgUnitId || "",
      managerUserId: t.managerUserId || "",
      active: Boolean(t.active),
    });
  };

  const submitEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    try {
      await api.fetch(`/teams/${editing.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editForm.name,
          orgUnitId: editForm.orgUnitId,
          managerUserId: editForm.managerUserId || null,
          active: editForm.active,
        }),
      });
      setEditing(null);
      flash("ok", `Updated team ${editing.code}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const addMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTeam) return;
    try {
      await api.fetch(`/teams/${selectedTeam.id}/members`, {
        method: "POST",
        body: JSON.stringify(memberForm),
      });
      flash("ok", "Team membership saved.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const removeMember = async (teamId: string, userId: string) => {
    try {
      await api.fetch(`/teams/${teamId}/members/${userId}`, { method: "DELETE" });
      flash("ok", "Member removed from team.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const filteredTeams = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return teams;
    return teams.filter(
      (t) =>
        t.name.toLowerCase().includes(q) ||
        t.code.toLowerCase().includes(q) ||
        (t.orgUnitCode ?? "").toLowerCase().includes(q),
    );
  }, [teams, search]);

  return (
    <div className="split">
      <div className="card">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <h4 className="section-title" style={{ margin: 0 }}>Teams</h4>
          <button className="btn btn-primary btn-sm" onClick={() => setShowCreate(true)}>
            <Plus size={14} /> New Team
          </button>
        </div>
        <SearchBar value={search} onChange={setSearch} placeholder="Filter teams…" />
        {filteredTeams.map((t) => (
          <div
            key={t.id}
            className="task-item row-between"
            style={{ borderLeft: t.id === selectedTeamId ? "3px solid #0b66c3" : "3px solid transparent" }}
            onClick={() => setSelectedTeamId(t.id)}
          >
            <div>
              <strong>{t.name}</strong>
              {!t.active && <span className="badge badge-err" style={{ marginLeft: 6 }}>INACTIVE</span>}
              <div className="muted mono" style={{ fontSize: 11 }}>{t.code} · {t.orgUnitCode}</div>
            </div>
            <span className="badge">{t.members.length} members</span>
          </div>
        ))}
      </div>

      <div className="card">
        {selectedTeam ? (
          <>
            <div className="row-between" style={{ marginBottom: 10 }}>
              <div>
                <h4 className="section-title" style={{ margin: 0 }}>
                  {selectedTeam.name}{" "}
                  <span className={`badge ${selectedTeam.active ? "badge-ok" : "badge-err"}`} style={{ marginLeft: 6, verticalAlign: "middle" }}>
                    {selectedTeam.active ? "ACTIVE" : "INACTIVE"}
                  </span>
                </h4>
                <div className="muted" style={{ fontSize: 12 }}>
                  Org: <span className="mono">{selectedTeam.orgUnitCode}</span> · Manager: {selectedTeam.managerName || "Unassigned"}
                </div>
              </div>
              <button className="btn btn-ghost btn-sm" onClick={() => openEdit(selectedTeam)}>
                <Pencil size={13} /> Edit Team
              </button>
            </div>
            <form className="row" style={{ marginBottom: 12, flexWrap: "wrap" }} onSubmit={addMember}>
              <select className="input input-sm" style={{ flex: 1, minWidth: 180 }} value={memberForm.userId} onChange={(e) => setMemberForm({ ...memberForm, userId: e.target.value })}>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName} ({u.email})</option>)}
              </select>
              <select className="input input-sm" style={{ maxWidth: 130 }} value={memberForm.memberRole} onChange={(e) => setMemberForm({ ...memberForm, memberRole: e.target.value })}>
                {["MEMBER", "LEAD", "MANAGER"].map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
              <label className="row" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
                <input type="checkbox" checked={memberForm.isPrimary} onChange={(e) => setMemberForm({ ...memberForm, isPrimary: e.target.checked })} /> Primary
              </label>
              <button type="submit" className="btn btn-primary btn-sm"><UserPlus size={13} /> Add / Update</button>
            </form>
            <table className="data-table">
              <thead><tr><th>User</th><th>Role</th><th>Primary</th><th></th></tr></thead>
              <tbody>
                {selectedTeam.members.map((m) => (
                  <tr key={m.userId}>
                    <td><strong>{m.displayName}</strong><div className="muted" style={{ fontSize: 11 }}>{m.email}</div></td>
                    <td><span className="badge badge-info">{m.memberRole}</span></td>
                    <td>{m.isPrimary ? <span className="badge badge-ok">Yes</span> : "—"}</td>
                    <td style={{ textAlign: "right" }}>
                      <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void removeMember(selectedTeam.id, m.userId)}>
                        <Trash2 size={13} />
                      </button>
                    </td>
                  </tr>
                ))}
                {selectedTeam.members.length === 0 && (
                  <tr><td colSpan={4} className="muted center">No team members yet.</td></tr>
                )}
              </tbody>
            </table>
          </>
        ) : (
          <div className="muted">Select a team to manage membership.</div>
        )}
      </div>

      {showCreate && (
        <Modal title="New Team" onClose={() => setShowCreate(false)}>
          <form onSubmit={submitNew}>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Code *</label>
                <input className="input" required value={teamForm.code} onChange={(e) => setTeamForm({ ...teamForm, code: e.target.value })} placeholder="TEAM_APAC_SSI" />
              </div>
              <div>
                <label className="field-label">Org Unit</label>
                <select className="input" value={teamForm.orgUnitId || orgUnits[0]?.id || ""} onChange={(e) => setTeamForm({ ...teamForm, orgUnitId: e.target.value })}>
                  {orgUnits.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                </select>
              </div>
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Team Name *</label>
              <input className="input" required value={teamForm.name} onChange={(e) => setTeamForm({ ...teamForm, name: e.target.value })} />
            </div>
            <div style={{ marginBottom: 14 }}>
              <label className="field-label">Manager</label>
              <select className="input" value={teamForm.managerUserId} onChange={(e) => setTeamForm({ ...teamForm, managerUserId: e.target.value })}>
                <option value="">(Unassigned)</option>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
              </select>
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-ghost" onClick={() => setShowCreate(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Create Team</button>
            </div>
          </form>
        </Modal>
      )}

      {editing && (
        <Modal title={<>Edit Team (<span className="mono">{editing.code}</span>)</>} onClose={() => setEditing(null)}>
          <form onSubmit={submitEdit}>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Team Name *</label>
              <input className="input" required value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} />
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Org Unit</label>
              <select className="input" value={editForm.orgUnitId} onChange={(e) => setEditForm({ ...editForm, orgUnitId: e.target.value })}>
                {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
              </select>
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Manager</label>
              <select className="input" value={editForm.managerUserId} onChange={(e) => setEditForm({ ...editForm, managerUserId: e.target.value })}>
                <option value="">(Unassigned)</option>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
              </select>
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
