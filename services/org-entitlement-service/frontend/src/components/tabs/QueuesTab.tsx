import React, { useEffect, useMemo, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import type { ApiClient } from "../../api";
import { Modal } from "../Modal";
import { SearchBar } from "../SearchBar";
import type { FlashFn, LookupOption, OrgUnit, OrgUser, QueueGrant, Team, WorkQueue } from "../../types";
import { formatTags, parseTags } from "../../utils";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  onRefresh: () => Promise<void>;
  queues: WorkQueue[];
  grants: QueueGrant[];
  teams: Team[];
  users: OrgUser[];
  orgUnits: OrgUnit[];
  indentedOrgs: (OrgUnit & { depth: number })[];
  legalEntities: OrgUnit[];
  calendarOptions: LookupOption[];
  sensitivityOptions: LookupOption[];
}

export function QueuesTab({
  api, flash, onRefresh, queues, grants, teams, users, orgUnits, indentedOrgs,
  legalEntities, calendarOptions, sensitivityOptions,
}: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const defaultCal = calendarOptions[0]?.value ?? "GLOBAL";
  const [showCreate, setShowCreate] = useState(false);
  const [queueForm, setQueueForm] = useState({
    code: "", name: "", teamId: "", orgUnitId: "", legalEntityId: "", regionCode: "EMEA",
    acceptanceMode: "DIRECT", assignmentMode: "PULL", businessCalendarCode: defaultCal,
    maxSensitivityTier: "CONFIDENTIAL", clearedBarrierTags: "",
  });
  const [editing, setEditing] = useState<WorkQueue | null>(null);
  const [editForm, setEditForm] = useState({
    name: "", teamId: "", orgUnitId: "", legalEntityId: "", regionCode: "",
    acceptanceMode: "DIRECT", assignmentMode: "PULL", businessCalendarCode: "GLOBAL",
    maxSensitivityTier: "CONFIDENTIAL", clearedBarrierTags: "", active: true,
  });
  const [grantForm, setGrantForm] = useState({
    queueId: queues[0]?.id ?? "",
    principalType: "TEAM",
    principalId: teams[0]?.id ?? "",
    queueRole: "WORKER",
  });

  useEffect(() => {
    setGrantForm((f) => ({
      ...f,
      queueId: f.queueId || queues[0]?.id || "",
      principalId: f.principalId || (f.principalType === "TEAM" ? teams[0]?.id ?? "" : users[0]?.id ?? ""),
    }));
  }, [queues, teams, users]);

  const submitNew = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await api.fetch<WorkQueue>("/queues", {
        method: "POST",
        body: JSON.stringify({
          code: queueForm.code,
          name: queueForm.name,
          teamId: queueForm.teamId || teams[0]?.id,
          orgUnitId: queueForm.orgUnitId || orgUnits[0]?.id,
          legalEntityId: queueForm.legalEntityId || null,
          regionCode: queueForm.regionCode || null,
          acceptanceMode: queueForm.acceptanceMode,
          assignmentMode: queueForm.assignmentMode,
          businessCalendarCode: queueForm.businessCalendarCode || defaultCal,
          maxSensitivityTier: queueForm.maxSensitivityTier,
          clearedBarrierTags: parseTags(queueForm.clearedBarrierTags),
        }),
      });
      setShowCreate(false);
      setQueueForm({
        code: "", name: "", teamId: "", orgUnitId: "", legalEntityId: "", regionCode: "EMEA",
        acceptanceMode: "DIRECT", assignmentMode: "PULL", businessCalendarCode: defaultCal,
        maxSensitivityTier: "CONFIDENTIAL", clearedBarrierTags: "",
      });
      flash("ok", `Created queue ${created.code}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEdit = (q: WorkQueue) => {
    setEditing(q);
    setEditForm({
      name: q.name || "",
      teamId: q.teamId || "",
      orgUnitId: q.orgUnitId || "",
      legalEntityId: q.legalEntityId || "",
      regionCode: q.regionCode || "",
      acceptanceMode: q.acceptanceMode || "DIRECT",
      assignmentMode: q.assignmentMode || "PULL",
      businessCalendarCode: q.businessCalendarCode || "GLOBAL",
      maxSensitivityTier: q.maxSensitivityTier || "CONFIDENTIAL",
      clearedBarrierTags: formatTags(q.clearedBarrierTags),
      active: Boolean(q.active),
    });
  };

  const submitEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    try {
      await api.fetch(`/queues/${editing.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editForm.name,
          teamId: editForm.teamId,
          orgUnitId: editForm.orgUnitId,
          legalEntityId: editForm.legalEntityId || null,
          regionCode: editForm.regionCode || null,
          acceptanceMode: editForm.acceptanceMode,
          assignmentMode: editForm.assignmentMode,
          businessCalendarCode: editForm.businessCalendarCode,
          maxSensitivityTier: editForm.maxSensitivityTier,
          clearedBarrierTags: parseTags(editForm.clearedBarrierTags),
          active: editForm.active,
        }),
      });
      setEditing(null);
      flash("ok", `Updated queue ${editing.code}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const patchQueue = async (q: WorkQueue, patch: Record<string, any>) => {
    try {
      await api.fetch(`/queues/${q.id}`, { method: "PATCH", body: JSON.stringify(patch) });
      flash("ok", `Updated queue ${q.code}.`);
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const addGrant = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.fetch("/queue-grants", { method: "POST", body: JSON.stringify(grantForm) });
      flash("ok", "Queue access grant added.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const revokeGrant = async (id: string) => {
    try {
      await api.fetch(`/queue-grants/${id}`, { method: "DELETE" });
      flash("ok", "Queue access grant revoked.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const renderCalendarInput = (
    value: string,
    onChange: (next: string) => void,
    compact = false,
  ) => {
    if (calendarOptions.length === 0) {
      return (
        <input
          className={`input mono ${compact ? "input-sm" : ""}`}
          style={compact ? { maxWidth: 130 } : undefined}
          value={value}
          onChange={(e) => onChange(e.target.value.toUpperCase())}
          placeholder="GLOBAL"
          title="Calendar code (supplied externally or enter code directly)"
        />
      );
    }
    return (
      <select
        className={`input ${compact ? "input-sm" : ""}`}
        style={compact ? { maxWidth: 130 } : undefined}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {calendarOptions.map((c) => (
          <option key={c.value} value={c.value}>{compact ? c.value : c.label}</option>
        ))}
        {!calendarOptions.some((c) => c.value === value) && (
          <option value={value}>{value}</option>
        )}
      </select>
    );
  };

  const sensValues = sensitivityOptions.length > 0
    ? sensitivityOptions
    : [
        { value: "PUBLIC_INTERNAL", label: "PUBLIC_INTERNAL" },
        { value: "CONFIDENTIAL", label: "CONFIDENTIAL" },
        { value: "PII_SENSITIVE", label: "PII_SENSITIVE" },
        { value: "RESTRICTED_MNPI", label: "RESTRICTED_MNPI" },
      ];

  const filteredQueues = useMemo(() => {
    const q = search.trim().toLowerCase();
    return queues.filter((item) => {
      if (statusFilter === "ACTIVE" && !item.active) return false;
      if (statusFilter === "INACTIVE" && item.active) return false;
      if (!q) return true;
      return (
        item.code.toLowerCase().includes(q) ||
        item.name.toLowerCase().includes(q) ||
        (item.teamName ?? "").toLowerCase().includes(q) ||
        (item.regionCode ?? "").toLowerCase().includes(q) ||
        (item.legalEntityCode ?? "").toLowerCase().includes(q)
      );
    });
  }, [queues, search, statusFilter]);

  return (
    <>
      <div className="card">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <h3 style={{ margin: 0, fontSize: 15 }}>Work Queues</h3>
          <button className="btn btn-primary btn-sm" onClick={() => setShowCreate(true)}>
            <Plus size={14} /> New Queue
          </button>
        </div>
        <SearchBar
          value={search}
          onChange={setSearch}
          placeholder="Filter queues by code, name, team, region…"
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
              <tr><th>Code</th><th>Name</th><th>Team</th><th>LE / Region</th><th>Max Sens.</th><th>Acceptance</th><th>Calendar</th><th>Status</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {filteredQueues.map((q) => (
                <tr key={q.id}>
                  <td className="mono">{q.code}</td>
                  <td>
                    <strong>{q.name}</strong>
                    {(q.clearedBarrierTags ?? []).length > 0 && (
                      <div style={{ marginTop: 2 }}>
                        {q.clearedBarrierTags!.map((b) => (
                          <span key={b} className="badge badge-warn" style={{ marginRight: 3, fontSize: 10 }}>{b}</span>
                        ))}
                      </div>
                    )}
                  </td>
                  <td>{q.teamName}</td>
                  <td style={{ fontSize: 11.5 }}>
                    <div className="mono">{q.legalEntityCode || "—"}</div>
                    <div className="muted">{q.regionCode || "—"}</div>
                  </td>
                  <td><span className="badge">{q.maxSensitivityTier || "CONFIDENTIAL"}</span></td>
                  <td>
                    <select
                      className="input input-sm"
                      style={{ maxWidth: 165 }}
                      value={q.acceptanceMode}
                      onChange={(e) => void patchQueue(q, { acceptanceMode: e.target.value })}
                    >
                      <option value="DIRECT">DIRECT</option>
                      <option value="ACCEPT_REQUIRED">ACCEPT_REQUIRED</option>
                    </select>
                  </td>
                  <td>
                    {calendarOptions.length > 0 ? (
                      renderCalendarInput(
                        q.businessCalendarCode,
                        (v) => void patchQueue(q, { businessCalendarCode: v }),
                        true,
                      )
                    ) : (
                      <span className="mono">{q.businessCalendarCode}</span>
                    )}
                  </td>
                  <td><span className={`badge ${q.active ? "badge-ok" : "badge-err"}`}>{q.active ? "ACTIVE" : "INACTIVE"}</span></td>
                  <td>
                    <div className="row" style={{ gap: 4 }}>
                      <button className="btn btn-ghost btn-sm" onClick={() => openEdit(q)}>
                        <Pencil size={12} /> Edit
                      </button>
                      <button className="btn btn-ghost btn-sm" onClick={() => void patchQueue(q, { active: !q.active })}>
                        {q.active ? "Disable" : "Enable"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h4 className="section-title" style={{ marginTop: 0 }}>Queue Access Grants</h4>
        <form className="row" style={{ marginBottom: 12, flexWrap: "wrap" }} onSubmit={addGrant}>
          <select className="input input-sm" style={{ maxWidth: 220 }} value={grantForm.queueId} onChange={(e) => setGrantForm({ ...grantForm, queueId: e.target.value })}>
            {queues.map((q) => <option key={q.id} value={q.id}>{q.code}</option>)}
          </select>
          <select
            className="input input-sm"
            style={{ maxWidth: 110 }}
            value={grantForm.principalType}
            onChange={(e) => {
              const pt = e.target.value;
              const firstId = pt === "TEAM" ? teams[0]?.id ?? "" : users[0]?.id ?? "";
              setGrantForm({ ...grantForm, principalType: pt, principalId: firstId });
            }}
          >
            <option value="TEAM">TEAM</option>
            <option value="USER">USER</option>
          </select>
          <select className="input input-sm" style={{ maxWidth: 260 }} value={grantForm.principalId} onChange={(e) => setGrantForm({ ...grantForm, principalId: e.target.value })}>
            {grantForm.principalType === "TEAM"
              ? teams.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.code})</option>)
              : users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
          </select>
          <select className="input input-sm" style={{ maxWidth: 140 }} value={grantForm.queueRole} onChange={(e) => setGrantForm({ ...grantForm, queueRole: e.target.value })}>
            {["WORKER", "CHECKER", "SUPERVISOR", "OBSERVER"].map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
          <button type="submit" className="btn btn-primary btn-sm"><Plus size={13} /> Grant Access</button>
        </form>
        <table className="data-table">
          <thead><tr><th>Queue</th><th>Principal Type</th><th>Principal</th><th>Role</th><th></th></tr></thead>
          <tbody>
            {grants.map((g) => (
              <tr key={g.id}>
                <td className="mono">{g.queueCode}</td>
                <td><span className="badge">{g.principalType}</span></td>
                <td>{g.principalName}</td>
                <td><span className="badge badge-info">{g.queueRole}</span></td>
                <td style={{ textAlign: "right" }}>
                  <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revokeGrant(g.id)}>
                    <Trash2 size={13} /> Revoke
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showCreate && (
        <Modal title="New Work Queue" onClose={() => setShowCreate(false)}>
          <form onSubmit={submitNew}>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Code *</label>
                <input className="input" required value={queueForm.code} onChange={(e) => setQueueForm({ ...queueForm, code: e.target.value })} placeholder="BO_SSI_APAC" />
              </div>
              <div>
                <label className="field-label">Team</label>
                <select className="input" value={queueForm.teamId || teams[0]?.id || ""} onChange={(e) => setQueueForm({ ...queueForm, teamId: e.target.value })}>
                  {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </select>
              </div>
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Queue Name *</label>
              <input className="input" required value={queueForm.name} onChange={(e) => setQueueForm({ ...queueForm, name: e.target.value })} />
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Org Unit</label>
                <select className="input" value={queueForm.orgUnitId || orgUnits[0]?.id || ""} onChange={(e) => setQueueForm({ ...queueForm, orgUnitId: e.target.value })}>
                  {orgUnits.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
                </select>
              </div>
              <div>
                <label className="field-label">Legal Entity</label>
                <select className="input" value={queueForm.legalEntityId} onChange={(e) => setQueueForm({ ...queueForm, legalEntityId: e.target.value })}>
                  <option value="">(Any)</option>
                  {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code}</option>)}
                </select>
              </div>
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Region</label>
                <input className="input" value={queueForm.regionCode} onChange={(e) => setQueueForm({ ...queueForm, regionCode: e.target.value })} />
              </div>
              <div>
                <label className="field-label">Max Sensitivity Tier</label>
                <select className="input" value={queueForm.maxSensitivityTier} onChange={(e) => setQueueForm({ ...queueForm, maxSensitivityTier: e.target.value })}>
                  {sensValues.map((s) => <option key={s.value} value={s.value}>{s.value}</option>)}
                </select>
              </div>
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Acceptance Mode</label>
                <select className="input" value={queueForm.acceptanceMode} onChange={(e) => setQueueForm({ ...queueForm, acceptanceMode: e.target.value })}>
                  <option value="DIRECT">DIRECT</option>
                  <option value="ACCEPT_REQUIRED">ACCEPT_REQUIRED</option>
                </select>
              </div>
              <div>
                <label className="field-label">Business Calendar</label>
                {renderCalendarInput(queueForm.businessCalendarCode, (v) => setQueueForm({ ...queueForm, businessCalendarCode: v }))}
              </div>
            </div>
            <div style={{ marginBottom: 14 }}>
              <label className="field-label">Cleared Barrier Tags (comma-sep.)</label>
              <input className="input mono" placeholder="MNPI_PROJECT_ATLAS" value={queueForm.clearedBarrierTags} onChange={(e) => setQueueForm({ ...queueForm, clearedBarrierTags: e.target.value })} />
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-ghost" onClick={() => setShowCreate(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Create Queue</button>
            </div>
          </form>
        </Modal>
      )}

      {editing && (
        <Modal title={<>Edit Work Queue (<span className="mono">{editing.code}</span>)</>} onClose={() => setEditing(null)}>
          <form onSubmit={submitEdit}>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Queue Name *</label>
              <input className="input" required value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} />
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Team</label>
                <select className="input" value={editForm.teamId} onChange={(e) => setEditForm({ ...editForm, teamId: e.target.value })}>
                  {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </select>
              </div>
              <div>
                <label className="field-label">Org Unit</label>
                <select className="input" value={editForm.orgUnitId} onChange={(e) => setEditForm({ ...editForm, orgUnitId: e.target.value })}>
                  {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
                </select>
              </div>
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Region</label>
                <input className="input" value={editForm.regionCode} onChange={(e) => setEditForm({ ...editForm, regionCode: e.target.value })} />
              </div>
              <div>
                <label className="field-label">Legal Entity</label>
                <select className="input" value={editForm.legalEntityId} onChange={(e) => setEditForm({ ...editForm, legalEntityId: e.target.value })}>
                  <option value="">(Any)</option>
                  {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code}</option>)}
                </select>
              </div>
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Business Calendar</label>
                {renderCalendarInput(editForm.businessCalendarCode, (v) => setEditForm({ ...editForm, businessCalendarCode: v }))}
              </div>
              <div>
                <label className="field-label">Max Sensitivity Tier</label>
                <select className="input" value={editForm.maxSensitivityTier} onChange={(e) => setEditForm({ ...editForm, maxSensitivityTier: e.target.value })}>
                  {sensValues.map((s) => <option key={s.value} value={s.value}>{s.value}</option>)}
                  {!sensValues.some((s) => s.value === editForm.maxSensitivityTier) && (
                    <option value={editForm.maxSensitivityTier}>{editForm.maxSensitivityTier}</option>
                  )}
                </select>
              </div>
            </div>
            <div style={{ marginBottom: 10 }}>
              <label className="field-label">Cleared Barrier Tags (comma-sep.)</label>
              <input className="input mono" placeholder="MNPI_PROJECT_ATLAS" value={editForm.clearedBarrierTags} onChange={(e) => setEditForm({ ...editForm, clearedBarrierTags: e.target.value })} />
            </div>
            <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
              <div>
                <label className="field-label">Acceptance Mode</label>
                <select className="input" value={editForm.acceptanceMode} onChange={(e) => setEditForm({ ...editForm, acceptanceMode: e.target.value })}>
                  <option value="DIRECT">DIRECT</option>
                  <option value="ACCEPT_REQUIRED">ACCEPT_REQUIRED</option>
                </select>
              </div>
              <div>
                <label className="field-label">Assignment Mode</label>
                <select className="input" value={editForm.assignmentMode} onChange={(e) => setEditForm({ ...editForm, assignmentMode: e.target.value })}>
                  <option value="PULL">PULL</option>
                  <option value="PUSH">PUSH</option>
                  <option value="ROUND_ROBIN">ROUND_ROBIN</option>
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
    </>
  );
}
