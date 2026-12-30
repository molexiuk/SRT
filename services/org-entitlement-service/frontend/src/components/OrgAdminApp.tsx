import { useCallback, useEffect, useMemo, useState } from "react";
import { Building2, CalendarClock, Inbox, Lock, Search, Shield, UserCheck, Users } from "lucide-react";
import type { ApiClient } from "../api";
import { AccessTesterTab } from "./tabs/AccessTesterTab";
import { BarriersTab } from "./tabs/BarriersTab";
import { DelegationsTab } from "./tabs/DelegationsTab";
import { HierarchyTab } from "./tabs/HierarchyTab";
import { QueuesTab } from "./tabs/QueuesTab";
import { RolesTab } from "./tabs/RolesTab";
import { TeamsTab } from "./tabs/TeamsTab";
import { UsersTab } from "./tabs/UsersTab";
import {
  ORG_TABS,
  type BarrierClearance,
  type Delegation,
  type FlashFn,
  type LookupOption,
  type OrgTab,
  type OrgUnit,
  type OrgUser,
  type QueueGrant,
  type Role,
  type RoleAssignment,
  type Team,
  type WorkQueue,
} from "../types";
import { buildIndentedOrgList } from "../utils";

export interface OrgAdminAppProps {
  api: ApiClient;
  flash: FlashFn;
  initialTab?: OrgTab;
  syncUrl?: boolean;
  basePath?: string;
  calendarOptions?: LookupOption[];
}

function readTabFromUrl(fallback: OrgTab): OrgTab {
  const raw = new URLSearchParams(window.location.search).get("tab");
  if (raw && ORG_TABS.includes(raw as OrgTab)) return raw as OrgTab;
  return fallback;
}

function buildUrl(basePath: string, tab: OrgTab): string {
  const cleanBase = basePath || window.location.pathname;
  return tab === "hierarchy" ? cleanBase : `${cleanBase}?tab=${encodeURIComponent(tab)}`;
}

export function OrgAdminApp({
  api,
  flash,
  initialTab = "hierarchy",
  syncUrl = false,
  basePath = "",
  calendarOptions = [],
}: OrgAdminAppProps) {
  const [tab, setTab] = useState<OrgTab>(() => (syncUrl ? readTabFromUrl(initialTab) : initialTab));
  const [loading, setLoading] = useState(true);
  const [inspectUserId, setInspectUserId] = useState("");

  const [orgUnits, setOrgUnits] = useState<OrgUnit[]>([]);
  const [teams, setTeams] = useState<Team[]>([]);
  const [queues, setQueues] = useState<WorkQueue[]>([]);
  const [grants, setGrants] = useState<QueueGrant[]>([]);
  const [users, setUsers] = useState<OrgUser[]>([]);
  const [roles, setRoles] = useState<Role[]>([]);
  const [availablePerms, setAvailablePerms] = useState<string[]>([]);
  const [assignments, setAssignments] = useState<RoleAssignment[]>([]);
  const [delegations, setDelegations] = useState<Delegation[]>([]);
  const [barriers, setBarriers] = useState<BarrierClearance[]>([]);
  const [sensitivityOptions, setSensitivityOptions] = useState<LookupOption[]>([]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [ouRes, tRes, qRes, gRes, uRes, rRes, aRes, dRes, bRes, sensRes] = await Promise.all([
        api.fetch<{ items: OrgUnit[] }>("/org-units?includeInactive=true"),
        api.fetch<{ items: Team[] }>("/teams"),
        api.fetch<{ items: WorkQueue[] }>("/queues?includeInactive=true"),
        api.fetch<{ items: QueueGrant[] }>("/queue-grants"),
        api.fetch<{ items: OrgUser[] }>("/users"),
        api.fetch<{ items: Role[]; availablePermissions?: string[] }>("/roles"),
        api.fetch<{ items: RoleAssignment[] }>("/role-assignments"),
        api.fetch<{ items: Delegation[] }>("/delegations"),
        api.fetch<{ items: BarrierClearance[] }>("/barrier-clearances"),
        api.fetch<{ items: LookupOption[] }>("/sensitivity-tiers/lookup?limit=50").catch(() => ({ items: [] })),
      ]);
      setOrgUnits(ouRes.items ?? []);
      setTeams(tRes.items ?? []);
      setQueues(qRes.items ?? []);
      setGrants(gRes.items ?? []);
      setUsers(uRes.items ?? []);
      setRoles(rRes.items ?? []);
      setAvailablePerms(rRes.availablePermissions ?? []);
      setAssignments(aRes.items ?? []);
      setDelegations(dRes.items ?? []);
      setBarriers(bRes.items ?? []);
      setSensitivityOptions(sensRes.items ?? []);
      setInspectUserId((prev) => prev || uRes.items?.[0]?.id || "");
    } catch (err: any) {
      flash("err", err?.message || "Failed loading org & entitlement data");
    } finally {
      setLoading(false);
    }
  }, [api, flash]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!syncUrl) return;
    const onPop = () => setTab(readTabFromUrl(initialTab));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [syncUrl, initialTab]);

  const switchTab = useCallback(
    (next: OrgTab) => {
      setTab(next);
      if (syncUrl) {
        window.history.pushState({}, "", buildUrl(basePath, next));
      }
    },
    [syncUrl, basePath],
  );

  const openAccessInspector = useCallback(
    (uid: string) => {
      setInspectUserId(uid);
      switchTab("access");
    },
    [switchTab],
  );

  const indentedOrgs = useMemo(() => buildIndentedOrgList(orgUnits), [orgUnits]);
  const legalEntities = useMemo(() => orgUnits.filter((o) => o.nodeType === "LEGAL_ENTITY"), [orgUnits]);
  const orgById = useMemo(() => new Map(orgUnits.map((o) => [o.id, o])), [orgUnits]);
  const activeQueues = useMemo(() => queues.filter((q) => q.active).length, [queues]);
  const activeUsers = useMemo(() => users.filter((u) => u.active).length, [users]);
  const activeBarriers = useMemo(() => barriers.filter((b) => b.status === "ACTIVE").length, [barriers]);
  const activeDelegations = useMemo(
    () => delegations.filter((d) => d.status === "ACTIVE" || d.status === "SCHEDULED").length,
    [delegations],
  );

  return (
    <div>
      {!loading && (
        <div className="kpi-grid">
          <button type="button" className={`kpi-card ${tab === "hierarchy" ? "active" : ""}`} onClick={() => switchTab("hierarchy")}>
            <div>
              <div className="kpi-label">Org Units</div>
              <div className="kpi-value">{orgUnits.length}</div>
            </div>
            <span className="kpi-icon kpi-icon-blue"><Building2 size={16} /></span>
          </button>
          <button type="button" className={`kpi-card ${tab === "teams" ? "active" : ""}`} onClick={() => switchTab("teams")}>
            <div>
              <div className="kpi-label">Teams</div>
              <div className="kpi-value">{teams.length}</div>
            </div>
            <span className="kpi-icon kpi-icon-blue"><Users size={16} /></span>
          </button>
          <button type="button" className={`kpi-card ${tab === "queues" ? "active" : ""}`} onClick={() => switchTab("queues")}>
            <div>
              <div className="kpi-label">Active Queues</div>
              <div className="kpi-value">{activeQueues}</div>
            </div>
            <span className="kpi-icon kpi-icon-green"><Inbox size={16} /></span>
          </button>
          <button type="button" className={`kpi-card ${tab === "users" ? "active" : ""}`} onClick={() => switchTab("users")}>
            <div>
              <div className="kpi-label">Active Users</div>
              <div className="kpi-value">{activeUsers}</div>
            </div>
            <span className="kpi-icon kpi-icon-green"><UserCheck size={16} /></span>
          </button>
          <button type="button" className={`kpi-card ${tab === "roles" ? "active" : ""}`} onClick={() => switchTab("roles")}>
            <div>
              <div className="kpi-label">Roles</div>
              <div className="kpi-value">{roles.length}</div>
            </div>
            <span className="kpi-icon kpi-icon-blue"><Shield size={16} /></span>
          </button>
          <button
            type="button"
            className={`kpi-card ${tab === "barriers" || tab === "delegations" ? "active" : ""}`}
            onClick={() => switchTab(activeBarriers > 0 ? "barriers" : "delegations")}
          >
            <div>
              <div className="kpi-label">Barriers / Deleg.</div>
              <div className="kpi-value">{activeBarriers} / {activeDelegations}</div>
            </div>
            <span className={`kpi-icon ${activeBarriers > 0 ? "kpi-icon-amber" : "kpi-icon-blue"}`}>
              <Lock size={16} />
            </span>
          </button>
        </div>
      )}

      <div className="tabs">
        <button className={`tab ${tab === "hierarchy" ? "active" : ""}`} onClick={() => switchTab("hierarchy")}>
          <Building2 size={14} /> Org Hierarchy ({orgUnits.length})
        </button>
        <button className={`tab ${tab === "teams" ? "active" : ""}`} onClick={() => switchTab("teams")}>
          <Users size={14} /> Teams &amp; Members ({teams.length})
        </button>
        <button className={`tab ${tab === "queues" ? "active" : ""}`} onClick={() => switchTab("queues")}>
          <Inbox size={14} /> Queues &amp; Grants ({queues.length})
        </button>
        <button className={`tab ${tab === "users" ? "active" : ""}`} onClick={() => switchTab("users")}>
          <UserCheck size={14} /> Users ({users.length})
        </button>
        <button className={`tab ${tab === "roles" ? "active" : ""}`} onClick={() => switchTab("roles")}>
          <Shield size={14} /> Roles &amp; Assignments ({roles.length})
        </button>
        <button className={`tab ${tab === "barriers" ? "active" : ""}`} onClick={() => switchTab("barriers")}>
          <Lock size={14} /> Barriers ({barriers.length})
        </button>
        <button className={`tab ${tab === "delegations" ? "active" : ""}`} onClick={() => switchTab("delegations")}>
          <CalendarClock size={14} /> Delegations ({delegations.length})
        </button>
        <button className={`tab ${tab === "access" ? "active" : ""}`} onClick={() => switchTab("access")}>
          <Search size={14} /> Access Tester
        </button>
      </div>

      {loading && <div className="card muted">Loading organization &amp; entitlement data…</div>}

      {!loading && tab === "hierarchy" && (
        <HierarchyTab
          api={api}
          flash={flash}
          onRefresh={loadAll}
          indentedOrgs={indentedOrgs}
          legalEntities={legalEntities}
        />
      )}

      {!loading && tab === "teams" && (
        <TeamsTab
          api={api}
          flash={flash}
          onRefresh={loadAll}
          teams={teams}
          users={users}
          orgUnits={orgUnits}
          indentedOrgs={indentedOrgs}
        />
      )}

      {!loading && tab === "queues" && (
        <QueuesTab
          api={api}
          flash={flash}
          onRefresh={loadAll}
          queues={queues}
          grants={grants}
          teams={teams}
          users={users}
          orgUnits={orgUnits}
          indentedOrgs={indentedOrgs}
          legalEntities={legalEntities}
          calendarOptions={calendarOptions}
          sensitivityOptions={sensitivityOptions}
        />
      )}

      {!loading && tab === "users" && (
        <UsersTab
          api={api}
          flash={flash}
          onRefresh={loadAll}
          onInspectUser={openAccessInspector}
          users={users}
          orgUnits={orgUnits}
          indentedOrgs={indentedOrgs}
        />
      )}

      {!loading && tab === "roles" && (
        <RolesTab
          api={api}
          flash={flash}
          onRefresh={loadAll}
          roles={roles}
          availablePerms={availablePerms}
          assignments={assignments}
          users={users}
          indentedOrgs={indentedOrgs}
          legalEntities={legalEntities}
        />
      )}

      {!loading && tab === "barriers" && (
        <BarriersTab
          api={api}
          flash={flash}
          onRefresh={loadAll}
          barriers={barriers}
          users={users}
        />
      )}

      {!loading && tab === "delegations" && (
        <DelegationsTab
          api={api}
          flash={flash}
          onRefresh={loadAll}
          delegations={delegations}
          users={users}
        />
      )}

      {!loading && tab === "access" && (
        <AccessTesterTab
          api={api}
          flash={flash}
          inspectUserId={inspectUserId}
          onSelectUserId={setInspectUserId}
          users={users}
          queues={queues}
          indentedOrgs={indentedOrgs}
          legalEntities={legalEntities}
          orgById={orgById}
          availablePerms={availablePerms}
        />
      )}
    </div>
  );
}
