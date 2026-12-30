import React, { useCallback, useEffect, useState } from "react";
import { Search, ShieldAlert, ShieldCheck } from "lucide-react";
import type { ApiClient } from "../../api";
import type { AuthzDecision, EffectiveProfile, FlashFn, OrgUnit, OrgUser, WorkQueue } from "../../types";
import { parseTags } from "../../utils";

interface Props {
  api: ApiClient;
  flash: FlashFn;
  inspectUserId: string;
  onSelectUserId: (id: string) => void;
  users: OrgUser[];
  queues: WorkQueue[];
  indentedOrgs: (OrgUnit & { depth: number })[];
  legalEntities: OrgUnit[];
  orgById: Map<string, OrgUnit>;
  availablePerms: string[];
}

export function AccessTesterTab({
  api, flash, inspectUserId, onSelectUserId, users, queues, indentedOrgs,
  legalEntities, orgById, availablePerms,
}: Props) {
  const [profile, setProfile] = useState<EffectiveProfile | null>(null);
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState({
    permission: "request:case:read",
    onBehalfOfUserId: "",
    resourceType: "REQUEST",
    ownerQueueId: "",
    ownerOrgId: "",
    legalEntityId: "",
    barrierTags: "",
    makerUserIds: "",
  });
  const [result, setResult] = useState<AuthzDecision | null>(null);

  const loadProfile = useCallback(async (uid: string) => {
    if (!uid) {
      setProfile(null);
      return;
    }
    setLoading(true);
    try {
      const prof = await api.fetch<EffectiveProfile>(`/users/${encodeURIComponent(uid)}/profile`);
      setProfile(prof);
    } catch (err: any) {
      setProfile(null);
      flash("err", err.message || "Failed loading effective user profile");
    } finally {
      setLoading(false);
    }
  }, [api, flash]);

  useEffect(() => {
    if (inspectUserId) {
      void loadProfile(inspectUserId);
    }
  }, [inspectUserId, loadProfile]);

  const runTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inspectUserId) return;
    try {
      const resource: Record<string, any> = { type: form.resourceType };
      if (form.ownerQueueId) resource.ownerQueueId = form.ownerQueueId;
      if (form.ownerOrgId) resource.ownerOrgId = form.ownerOrgId;
      if (form.legalEntityId) resource.legalEntityId = form.legalEntityId;
      const btags = parseTags(form.barrierTags);
      if (btags.length > 0) resource.barrierTags = btags;
      const makers = form.makerUserIds.split(",").map((s) => s.trim()).filter(Boolean);
      if (makers.length > 0) resource.makerUserIds = makers;
      const res = await api.fetch<AuthzDecision>("/authz/check", {
        method: "POST",
        body: JSON.stringify({
          actorUserId: inspectUserId,
          onBehalfOfUserId: form.onBehalfOfUserId || null,
          permission: form.permission,
          resource,
        }),
      });
      setResult(res);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  return (
    <div className="split">
      <div className="card">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <h4 className="section-title" style={{ margin: 0 }}>Effective Access Inspector</h4>
          <select
            className="input input-sm"
            style={{ maxWidth: 260 }}
            value={inspectUserId}
            onChange={(e) => {
              onSelectUserId(e.target.value);
              setResult(null);
            }}
          >
            {users.map((u) => <option key={u.id} value={u.id}>{u.displayName} ({u.orgUnitCode})</option>)}
          </select>
        </div>
        {loading && <div className="muted">Resolving PDP entitlement profile…</div>}
        {!loading && profile && (
          <div style={{ display: "grid", gap: 10, fontSize: 12.5 }}>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <span className="badge badge-info">Epoch {profile.policyEpoch}</span>
              <span className="badge">{profile.orgUnit?.code}</span>
              <span className={`badge ${profile.informationBarriersEnabled ? "badge-warn" : ""}`}>
                Barriers: {profile.informationBarriersEnabled ? "ENFORCED" : "DEFERRED (Phase 2)"}
              </span>
            </div>
            <div><strong>Roles:</strong> {(profile.roleCodes ?? []).join(", ") || "None"}</div>
            <div>
              <strong>Teams:</strong>{" "}
              {(profile.teams ?? []).length > 0
                ? profile.teams!.map((t) => `${t.code} (${t.role})`).join(", ")
                : "None"}
            </div>
            <div>
              <strong>Queues:</strong>{" "}
              {(profile.queues ?? []).length > 0
                ? profile.queues!.map((q) => `${q.code} (${q.role})`).join(", ")
                : "None"}
            </div>
            <div>
              <strong>Closure-Expanded Allowed Org Units ({(profile.allowedOrgIds ?? []).length}):</strong>
              <div className="row" style={{ gap: 4, flexWrap: "wrap", marginTop: 4 }}>
                {(profile.allowedOrgIds ?? []).map((id) => (
                  <span key={id} className="badge mono" style={{ fontSize: 10.5 }}>{orgById.get(id)?.code || id}</span>
                ))}
              </div>
            </div>
            <div>
              <strong>Cleared Barrier Tags:</strong>{" "}
              {(profile.clearedBarrierTags ?? []).length > 0
                ? profile.clearedBarrierTags!.map((b) => (
                    <span key={b} className="badge badge-warn mono" style={{ marginRight: 4 }}>{b}</span>
                  ))
                : <span className="muted">None</span>}
            </div>
            {Object.keys(profile.restrictedPermissionLegalEntities ?? {}).length > 0 && (
              <div>
                <strong>Legal Entity Restrictions:</strong>
                <div className="mono" style={{ fontSize: 11, marginTop: 4 }}>
                  {Object.entries(profile.restrictedPermissionLegalEntities!).map(([p, les]) => (
                    <div key={p}>{p}: {(les ?? []).map((id) => orgById.get(id)?.code || id).join(", ")}</div>
                  ))}
                </div>
              </div>
            )}
            <div>
              <strong>Effective Permissions ({(profile.permissions ?? []).length}):</strong>
              <div className="row" style={{ gap: 4, flexWrap: "wrap", marginTop: 4 }}>
                {(profile.permissions ?? []).map((p) => (
                  <span key={p} className="badge badge-ok mono" style={{ fontSize: 10 }}>{p}</span>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <h4 className="section-title" style={{ marginTop: 0 }}>Dry-Run Authz Check (&ldquo;Why Allowed / Denied?&rdquo;)</h4>
        <form onSubmit={runTest} style={{ display: "grid", gap: 10 }}>
          <div className="form-grid cols-2">
            <div>
              <label className="field-label">Permission</label>
              <select className="input input-sm mono" value={form.permission} onChange={(e) => setForm({ ...form, permission: e.target.value })}>
                {availablePerms.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
            </div>
            <div>
              <label className="field-label">Resource Type</label>
              <select className="input input-sm" value={form.resourceType} onChange={(e) => setForm({ ...form, resourceType: e.target.value })}>
                {["REQUEST", "TASK", "DOCUMENT", "CATALOG", "AUDIT", "CUSTOMER", "PRODUCT"].map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="form-grid cols-2">
            <div>
              <label className="field-label">On Behalf Of (Delegation check)</label>
              <select className="input input-sm" value={form.onBehalfOfUserId} onChange={(e) => setForm({ ...form, onBehalfOfUserId: e.target.value })}>
                <option value="">(Direct actor)</option>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
              </select>
            </div>
            <div>
              <label className="field-label">Resource Legal Entity</label>
              <select className="input input-sm" value={form.legalEntityId} onChange={(e) => setForm({ ...form, legalEntityId: e.target.value })}>
                <option value="">(None / Any)</option>
                {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code}</option>)}
              </select>
            </div>
          </div>
          <div className="form-grid cols-2">
            <div>
              <label className="field-label">Owner Queue</label>
              <select className="input input-sm" value={form.ownerQueueId} onChange={(e) => setForm({ ...form, ownerQueueId: e.target.value })}>
                <option value="">(None)</option>
                {queues.map((q) => <option key={q.id} value={q.id}>{q.code}</option>)}
              </select>
            </div>
            <div>
              <label className="field-label">Owner Org Unit</label>
              <select className="input input-sm" value={form.ownerOrgId} onChange={(e) => setForm({ ...form, ownerOrgId: e.target.value })}>
                <option value="">(None)</option>
                {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
              </select>
            </div>
          </div>
          <div className="form-grid cols-2">
            <div>
              <label className="field-label">Barrier Tags (comma-sep.)</label>
              <input className="input input-sm mono" placeholder="MNPI_PROJECT_ATLAS" value={form.barrierTags} onChange={(e) => setForm({ ...form, barrierTags: e.target.value })} />
            </div>
            <div>
              <label className="field-label">Maker User IDs (SoD test)</label>
              <input className="input input-sm mono" placeholder="uuid, uuid" value={form.makerUserIds} onChange={(e) => setForm({ ...form, makerUserIds: e.target.value })} />
            </div>
          </div>
          <div>
            <button type="submit" className="btn btn-primary btn-sm"><Search size={13} /> Evaluate Decision</button>
          </div>
        </form>

        {result && (
          <div className={`banner ${result.allowed ? "banner-ok" : "banner-err"}`} style={{ marginTop: 12 }}>
            {result.allowed ? <ShieldCheck size={16} /> : <ShieldAlert size={16} />}
            <div>
              <strong>{result.allowed ? "ALLOWED" : "DENIED"}</strong>{" "}
              <span className="badge mono">{result.decisionCode}</span>{" "}
              <span className="badge">epoch {result.policyEpoch}</span>
              {(result.maskedFields ?? []).length > 0 && (
                <div style={{ fontSize: 11.5, marginTop: 4 }}>
                  Masked fields: <span className="mono">{result.maskedFields!.join(", ")}</span>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
