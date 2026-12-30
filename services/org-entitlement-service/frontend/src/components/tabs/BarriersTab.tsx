import React, { useEffect, useMemo, useState } from "react";
import { Plus, XCircle } from "lucide-react";
import type { ApiClient } from "../../api";
import { SearchBar } from "../SearchBar";
import type { BarrierClearance, FlashFn, OrgUser } from "../../types";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  onRefresh: () => Promise<void>;
  barriers: BarrierClearance[];
  users: OrgUser[];
}

export function BarriersTab({ api, flash, onRefresh, barriers, users }: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [form, setForm] = useState({ userId: users[0]?.id ?? "", barrierCode: "", justification: "", validUntil: "" });

  useEffect(() => {
    setForm((f) => ({ ...f, userId: f.userId || users[0]?.id || "" }));
  }, [users]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const payload: Record<string, any> = {
        userId: form.userId,
        barrierCode: form.barrierCode,
        justification: form.justification,
      };
      if (form.validUntil) payload.validUntil = new Date(form.validUntil).toISOString();
      await api.fetch("/barrier-clearances", { method: "POST", body: JSON.stringify(payload) });
      setForm((f) => ({ ...f, barrierCode: "", justification: "", validUntil: "" }));
      flash("ok", "Barrier clearance granted and PDP cache invalidated.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const revoke = async (id: string) => {
    try {
      await api.fetch(`/barrier-clearances/${id}/revoke`, { method: "POST" });
      flash("ok", "Barrier clearance revoked.");
      await onRefresh();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const filteredBarriers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return barriers.filter((b) => {
      if (statusFilter !== "ALL" && b.status !== statusFilter) return false;
      if (!q) return true;
      return (
        b.displayName.toLowerCase().includes(q) ||
        b.email.toLowerCase().includes(q) ||
        b.barrierCode.toLowerCase().includes(q) ||
        b.justification.toLowerCase().includes(q)
      );
    });
  }, [barriers, search, statusFilter]);

  return (
    <div className="card">
      <div className="row-between" style={{ marginBottom: 10 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 15 }}>Information Barrier Clearances</h3>
          <div className="muted" style={{ fontSize: 12 }}>
            Wall-cross / deal-team clearances in <span className="mono">user_barrier_clearances</span>. Active enforcement follows <span className="mono">ENABLE_INFORMATION_BARRIERS</span>.
          </div>
        </div>
      </div>
      <form className="form-grid cols-2" style={{ marginBottom: 14, alignItems: "end" }} onSubmit={submit}>
        <div>
          <label className="field-label">User *</label>
          <select className="input input-sm" value={form.userId} onChange={(e) => setForm({ ...form, userId: e.target.value })}>
            {users.map((u) => <option key={u.id} value={u.id}>{u.displayName} ({u.email})</option>)}
          </select>
        </div>
        <div>
          <label className="field-label">Barrier Code *</label>
          <input className="input input-sm mono" required value={form.barrierCode} onChange={(e) => setForm({ ...form, barrierCode: e.target.value })} placeholder="MNPI_PROJECT_ATLAS" />
        </div>
        <div>
          <label className="field-label">Justification *</label>
          <input className="input input-sm" required minLength={5} value={form.justification} onChange={(e) => setForm({ ...form, justification: e.target.value })} placeholder="Compliance wall-cross ticket #WC-2026-041" />
        </div>
        <div className="row" style={{ gap: 8, alignItems: "flex-end" }}>
          <div style={{ flex: 1 }}>
            <label className="field-label">Valid Until (optional)</label>
            <input className="input input-sm" type="datetime-local" value={form.validUntil} onChange={(e) => setForm({ ...form, validUntil: e.target.value })} />
          </div>
          <button type="submit" className="btn btn-primary btn-sm"><Plus size={13} /> Grant Clearance</button>
        </div>
      </form>

      <SearchBar
        value={search}
        onChange={setSearch}
        placeholder="Filter by user, barrier code, justification…"
        statusFilter={statusFilter}
        onStatusChange={setStatusFilter}
        statusOptions={[
          { value: "ALL", label: "All Statuses" },
          { value: "ACTIVE", label: "Active" },
          { value: "REVOKED", label: "Revoked" },
          { value: "EXPIRED", label: "Expired" },
        ]}
      />
      <table className="data-table">
        <thead><tr><th>User</th><th>Barrier Code</th><th>Justification</th><th>Expires</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {filteredBarriers.map((b) => (
            <tr key={b.id}>
              <td><strong>{b.displayName}</strong><div className="muted" style={{ fontSize: 11 }}>{b.email}</div></td>
              <td><span className="badge badge-warn mono">{b.barrierCode}</span></td>
              <td>{b.justification}</td>
              <td style={{ fontSize: 11.5 }}>{b.validUntil ? new Date(b.validUntil).toLocaleString() : "No expiry"}</td>
              <td><span className={`badge ${b.status === "ACTIVE" ? "badge-ok" : "badge-err"}`}>{b.status}</span></td>
              <td style={{ textAlign: "right" }}>
                {b.status === "ACTIVE" && (
                  <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revoke(b.id)}>
                    <XCircle size={13} /> Revoke
                  </button>
                )}
              </td>
            </tr>
          ))}
          {barriers.length === 0 && (
            <tr><td colSpan={6} className="muted center" style={{ padding: 20 }}>No barrier clearances granted yet.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
