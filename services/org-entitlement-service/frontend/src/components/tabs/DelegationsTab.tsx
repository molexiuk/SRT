import React, { useEffect, useMemo, useState } from "react";
import { Plus, XCircle } from "lucide-react";
import type { ApiClient } from "../../api";
import { SearchBar } from "../SearchBar";
import type { Delegation, FlashFn, OrgUser } from "../../types";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  onRefresh: () => Promise<void>;
  delegations: Delegation[];
  users: OrgUser[];
}

export function DelegationsTab({ api, flash, onRefresh, delegations, users }: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [form, setForm] = useState(() => {
    const end = new Date(Date.now() + 7 * 86400 * 1000).toISOString().slice(0, 16);
    return {
      delegatorUserId: users[0]?.id ?? "",
      delegateUserId: users[1]?.id ?? users[0]?.id ?? "",
      scopeType: "ALL",
      reason: "",
      validFrom: "",
      validUntil: end,
    };
  });

  useEffect(() => {
    setForm((f) => ({
      ...f,
      delegatorUserId: f.delegatorUserId || users[0]?.id || "",
      delegateUserId: f.delegateUserId || users[1]?.id || users[0]?.id || "",
    }));
  }, [users]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const payload: Record<string, any> = {
        delegatorUserId: form.delegatorUserId,
        delegateUserId: form.delegateUserId,
        scopeType: form.scopeType,
        reason: form.reason,
        validUntil: new Date(form.validUntil).toISOString(),
      };
      if (form.validFrom) payload.validFrom = new Date(form.validFrom).toISOString();
      await api.fetch("/delegations", { method: "POST", body: JSON.stringify(payload) });
      flash("ok", "Acting-as delegation created.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const revoke = async (id: string) => {
    try {
      await api.fetch(`/delegations/${id}/revoke`, { method: "POST" });
      flash("ok", "Delegation revoked.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const filteredDelegations = useMemo(() => {
    const q = search.trim().toLowerCase();
    return delegations.filter((d) => {
      if (statusFilter !== "ALL" && d.status !== statusFilter) return false;
      if (!q) return true;
      return (
        d.delegatorName.toLowerCase().includes(q) ||
        d.delegateName.toLowerCase().includes(q) ||
        d.scopeType.toLowerCase().includes(q) ||
        (d.reason ?? "").toLowerCase().includes(q)
      );
    });
  }, [delegations, search, statusFilter]);

  return (
    <div className="card">
      <h3 style={{ marginTop: 0, fontSize: 15 }}>Out-of-Office &amp; Acting-As Delegations</h3>
      <form className="form-grid cols-3" style={{ marginBottom: 14, alignItems: "end" }} onSubmit={submit}>
        <div>
          <label className="field-label">Delegator (Away)</label>
          <select className="input input-sm" value={form.delegatorUserId} onChange={(e) => setForm({ ...form, delegatorUserId: e.target.value })}>
            {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
          </select>
        </div>
        <div>
          <label className="field-label">Delegate (Acting-As)</label>
          <select className="input input-sm" value={form.delegateUserId} onChange={(e) => setForm({ ...form, delegateUserId: e.target.value })}>
            {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
          </select>
        </div>
        <div>
          <label className="field-label">Scope</label>
          <select className="input input-sm" value={form.scopeType} onChange={(e) => setForm({ ...form, scopeType: e.target.value })}>
            <option value="ALL">ALL</option>
            <option value="QUEUE">QUEUE</option>
            <option value="APPROVALS">APPROVALS</option>
          </select>
        </div>
        <div>
          <label className="field-label">Valid From (optional — blank for now)</label>
          <input className="input input-sm" type="datetime-local" value={form.validFrom} onChange={(e) => setForm({ ...form, validFrom: e.target.value })} />
        </div>
        <div>
          <label className="field-label">Valid Until *</label>
          <input className="input input-sm" type="datetime-local" required value={form.validUntil} onChange={(e) => setForm({ ...form, validUntil: e.target.value })} />
        </div>
        <div>
          <label className="field-label">Reason</label>
          <input className="input input-sm" placeholder="Annual leave / desk coverage" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
        </div>
        <div>
          <button type="submit" className="btn btn-primary btn-sm"><Plus size={13} /> Create Delegation</button>
        </div>
      </form>

      <SearchBar
        value={search}
        onChange={setSearch}
        placeholder="Filter by delegator, delegate, scope, reason…"
        statusFilter={statusFilter}
        onStatusChange={setStatusFilter}
        statusOptions={[
          { value: "ALL", label: "All Statuses" },
          { value: "ACTIVE", label: "Active" },
          { value: "SCHEDULED", label: "Scheduled" },
          { value: "REVOKED", label: "Revoked" },
          { value: "EXPIRED", label: "Expired" },
        ]}
      />
      <table className="data-table">
        <thead><tr><th>Delegator</th><th>Delegate</th><th>Scope</th><th>Window</th><th>Reason</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {filteredDelegations.map((d) => (
            <tr key={d.id}>
              <td>{d.delegatorName}</td>
              <td>{d.delegateName}</td>
              <td><span className="badge">{d.scopeType}</span></td>
              <td style={{ fontSize: 11.5 }}>
                {new Date(d.validFrom).toLocaleString()} → {new Date(d.validUntil).toLocaleString()}
              </td>
              <td>{d.reason || "—"}</td>
              <td>
                <span className={`badge ${d.status === "ACTIVE" ? "badge-ok" : d.status === "SCHEDULED" ? "badge-info" : "badge-err"}`}>
                  {d.status}
                </span>
              </td>
              <td style={{ textAlign: "right" }}>
                {(d.status === "ACTIVE" || d.status === "SCHEDULED") && (
                  <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revoke(d.id)}>
                    <XCircle size={13} /> Revoke
                  </button>
                )}
              </td>
            </tr>
          ))}
          {delegations.length === 0 && (
            <tr><td colSpan={7} className="muted center" style={{ padding: 20 }}>No delegations configured yet.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
