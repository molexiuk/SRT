import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Building2,
  CalendarClock,
  Inbox,
  Lock,
  Pencil,
  Plus,
  Save,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
  XCircle,
} from "lucide-react";
import { apiFetch } from "../api/client";

type OrgTab = "hierarchy" | "teams" | "queues" | "users" | "roles" | "barriers" | "delegations" | "access";

interface Props {
  flash: (kind: "ok" | "err" | "warn", msg: string) => void;
}

const NODE_TYPES = ["GROUP", "REGION", "LEGAL_ENTITY", "DIVISION", "DEPARTMENT", "DESK", "TEAM"];

function parseTags(raw: string): string[] {
  return [...new Set(raw.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean))];
}

function formatTags(tags?: string[]): string {
  return (tags ?? []).join(", ");
}

function readOrgTabFromUrl(): OrgTab {
  const raw = new URLSearchParams(window.location.search).get("tab") ?? "hierarchy";
  const valid: OrgTab[] = ["hierarchy", "teams", "queues", "users", "roles", "barriers", "delegations", "access"];
  return valid.includes(raw as OrgTab) ? (raw as OrgTab) : "hierarchy";
}

function buildOrgUrl(tab: OrgTab): string {
  return tab === "hierarchy" ? "/admin/org" : `/admin/org?tab=${tab}`;
}

function buildIndentedOrgList(units: any[]): (any & { depth: number })[] {
  const byParent = new Map<string | null, any[]>();
  const ids = new Set(units.map((u) => u.id));
  for (const u of units) {
    const p = u.parentId && ids.has(u.parentId) ? u.parentId : null;
    if (!byParent.has(p)) byParent.set(p, []);
    byParent.get(p)!.push(u);
  }
  const out: (any & { depth: number })[] = [];
  const visit = (parentId: string | null, depth: number) => {
    const children = (byParent.get(parentId) ?? []).sort((a, b) => a.code.localeCompare(b.code));
    for (const c of children) {
      out.push({ ...c, depth });
      visit(c.id, depth + 1);
    }
  };
  visit(null, 0);
  return out;
}

function groupPermissions(perms: string[]): [string, string[]][] {
  const map = new Map<string, string[]>();
  for (const p of perms) {
    const grp = p.split(":")[0] || "other";
    if (!map.has(grp)) map.set(grp, []);
    map.get(grp)!.push(p);
  }
  return [...map.entries()].sort(([a], [b]) => a.localeCompare(b));
}

export function OrgAdminPage({ flash }: Props) {
  const [tab, setTab] = useState<OrgTab>(() => readOrgTabFromUrl());
  const [loading, setLoading] = useState(true);

  const [orgUnits, setOrgUnits] = useState<any[]>([]);
  const [teams, setTeams] = useState<any[]>([]);
  const [queues, setQueues] = useState<any[]>([]);
  const [grants, setGrants] = useState<any[]>([]);
  const [users, setUsers] = useState<any[]>([]);
  const [roles, setRoles] = useState<any[]>([]);
  const [availablePerms, setAvailablePerms] = useState<string[]>([]);
  const [assignments, setAssignments] = useState<any[]>([]);
  const [delegations, setDelegations] = useState<any[]>([]);
  const [barriers, setBarriers] = useState<any[]>([]);
  const [calendarOptions, setCalendarOptions] = useState<{ value: string; label: string }[]>([]);
  const [sensitivityOptions, setSensitivityOptions] = useState<{ value: string; label: string }[]>([]);

  // Org unit form state
  const [showOrgModal, setShowOrgModal] = useState(false);
  const [orgForm, setOrgForm] = useState({ code: "", name: "", nodeType: "TEAM", parentId: "", legalEntityId: "", regionCode: "EMEA", timezone: "Europe/London", defaultBarrierTags: "" });
  const [editingOrg, setEditingOrg] = useState<any | null>(null);
  const [editOrgForm, setEditOrgForm] = useState({ name: "", parentId: "", legalEntityId: "", regionCode: "", timezone: "UTC", defaultBarrierTags: "", active: true });

  // Teams tab state
  const [selectedTeamId, setSelectedTeamId] = useState<string>("");
  const [showTeamModal, setShowTeamModal] = useState(false);
  const [teamForm, setTeamForm] = useState({ code: "", name: "", orgUnitId: "", managerUserId: "" });
  const [editingTeam, setEditingTeam] = useState<any | null>(null);
  const [editTeamForm, setEditTeamForm] = useState({ name: "", orgUnitId: "", managerUserId: "", active: true });
  const [memberForm, setMemberForm] = useState({ userId: "", memberRole: "MEMBER", isPrimary: false });

  // Queues tab state
  const [showQueueModal, setShowQueueModal] = useState(false);
  const [queueForm, setQueueForm] = useState({
    code: "", name: "", teamId: "", orgUnitId: "", legalEntityId: "", regionCode: "EMEA",
    acceptanceMode: "DIRECT", assignmentMode: "PULL", businessCalendarCode: "TARGET2",
    maxSensitivityTier: "CONFIDENTIAL", clearedBarrierTags: "",
  });
  const [editingQueue, setEditingQueue] = useState<any | null>(null);
  const [editQueueForm, setEditQueueForm] = useState({
    name: "", teamId: "", orgUnitId: "", legalEntityId: "", regionCode: "",
    acceptanceMode: "DIRECT", assignmentMode: "PULL", businessCalendarCode: "GLOBAL",
    maxSensitivityTier: "CONFIDENTIAL", clearedBarrierTags: "", active: true,
  });
  const [grantForm, setGrantForm] = useState({ queueId: "", principalType: "TEAM", principalId: "", queueRole: "WORKER" });

  // Users tab state
  const [showUserModal, setShowUserModal] = useState(false);
  const [userForm, setUserForm] = useState({ displayName: "", email: "", employeeId: "", primaryOrgUnitId: "" });
  const [editingUser, setEditingUser] = useState<any | null>(null);
  const [editUserForm, setEditUserForm] = useState({ displayName: "", email: "", employeeId: "", primaryOrgUnitId: "", active: true });

  // Roles tab state
  const [selectedRoleId, setSelectedRoleId] = useState<string>("");
  const [editingRoleName, setEditingRoleName] = useState("");
  const [editingRolePerms, setEditingRolePerms] = useState<string[]>([]);
  const [showRoleModal, setShowRoleModal] = useState(false);
  const [newRoleForm, setNewRoleForm] = useState({ code: "", name: "" });
  const [assignForm, setAssignForm] = useState<{ userId: string; roleId: string; scopeOrgUnitId: string; scopeLevel: string; allowedLegalEntities: string[] }>({
    userId: "", roleId: "", scopeOrgUnitId: "", scopeLevel: "EXACT", allowedLegalEntities: [],
  });

  // Barriers tab state
  const [barrierForm, setBarrierForm] = useState({ userId: "", barrierCode: "", justification: "", validUntil: "" });

  // Delegations tab state
  const [delegForm, setDelegForm] = useState(() => {
    const end = new Date(Date.now() + 7 * 86400 * 1000).toISOString().slice(0, 16);
    return { delegatorUserId: "", delegateUserId: "", scopeType: "ALL", reason: "", validFrom: "", validUntil: end };
  });

  // Access Tester tab state
  const [inspectUserId, setInspectUserId] = useState<string>("");
  const [inspectedProfile, setInspectedProfile] = useState<any | null>(null);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [testAuthzForm, setTestAuthzForm] = useState({
    permission: "request:case:read",
    onBehalfOfUserId: "",
    resourceType: "REQUEST",
    ownerQueueId: "",
    ownerOrgId: "",
    legalEntityId: "",
    barrierTags: "",
    makerUserIds: "",
  });
  const [testAuthzResult, setTestAuthzResult] = useState<any | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [ouRes, tRes, qRes, gRes, uRes, rRes, aRes, dRes, bRes, calRes, sensRes] = await Promise.all([
        apiFetch<{ items: any[] }>("/admin/org/org-units?includeInactive=true"),
        apiFetch<{ items: any[] }>("/admin/org/teams"),
        apiFetch<{ items: any[] }>("/admin/org/queues?includeInactive=true"),
        apiFetch<{ items: any[] }>("/admin/org/queue-grants"),
        apiFetch<{ items: any[] }>("/admin/org/users"),
        apiFetch<{ items: any[]; availablePermissions: string[] }>("/admin/org/roles"),
        apiFetch<{ items: any[] }>("/admin/org/role-assignments"),
        apiFetch<{ items: any[] }>("/admin/org/delegations"),
        apiFetch<{ items: any[] }>("/admin/org/barrier-clearances"),
        apiFetch<{ items: { value: string; label: string }[] }>("/catalog/lookups/business_calendars?limit=100").catch(() => ({ items: [] })),
        apiFetch<{ items: { value: string; label: string }[] }>("/catalog/lookups/sensitivity_tiers?limit=50").catch(() => ({ items: [] })),
      ]);
      setOrgUnits(ouRes.items);
      setTeams(tRes.items);
      setQueues(qRes.items);
      setGrants(gRes.items);
      setUsers(uRes.items);
      setRoles(rRes.items);
      setAvailablePerms(rRes.availablePermissions ?? []);
      setAssignments(aRes.items);
      setDelegations(dRes.items);
      setBarriers(bRes.items);
      setCalendarOptions(calRes.items ?? []);
      setSensitivityOptions(sensRes.items ?? []);

      setSelectedTeamId((prev) => prev || tRes.items[0]?.id || "");
      setSelectedRoleId((prev) => {
        const chosen = prev ? rRes.items.find((x) => x.id === prev) : rRes.items[0];
        if (chosen) {
          setEditingRoleName(chosen.name);
          setEditingRolePerms(chosen.permissions ?? []);
          return chosen.id;
        }
        return "";
      });
      setGrantForm((f) => ({
        ...f,
        queueId: f.queueId || qRes.items[0]?.id || "",
        principalId: f.principalId || tRes.items[0]?.id || "",
      }));
      setAssignForm((f) => ({
        ...f,
        userId: f.userId || uRes.items[0]?.id || "",
        roleId: f.roleId || rRes.items[0]?.id || "",
        scopeOrgUnitId: f.scopeOrgUnitId || ouRes.items[0]?.id || "",
      }));
      setMemberForm((f) => ({ ...f, userId: f.userId || uRes.items[0]?.id || "" }));
      setBarrierForm((f) => ({ ...f, userId: f.userId || uRes.items[0]?.id || "" }));
      setInspectUserId((prev) => prev || uRes.items[0]?.id || "");
      setDelegForm((f) => ({
        ...f,
        delegatorUserId: f.delegatorUserId || uRes.items[0]?.id || "",
        delegateUserId: f.delegateUserId || uRes.items[1]?.id || uRes.items[0]?.id || "",
      }));
    } catch (err: any) {
      flash("err", err.message || "Failed loading org admin data");
    } finally {
      setLoading(false);
    }
  }, [flash]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    const onPop = () => setTab(readOrgTabFromUrl());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const switchTab = (next: OrgTab) => {
    setTab(next);
    window.history.pushState({}, "", buildOrgUrl(next));
  };

  const indentedOrgs = useMemo(() => buildIndentedOrgList(orgUnits), [orgUnits]);
  const legalEntities = useMemo(() => orgUnits.filter((o) => o.nodeType === "LEGAL_ENTITY"), [orgUnits]);
  const orgById = useMemo(() => new Map(orgUnits.map((o) => [o.id, o])), [orgUnits]);
  const selectedTeam = teams.find((t) => t.id === selectedTeamId) ?? null;
  const selectedRole = roles.find((r) => r.id === selectedRoleId) ?? null;
  const groupedPerms = useMemo(() => groupPermissions(availablePerms), [availablePerms]);

  const loadUserProfile = useCallback(async (uid: string) => {
    if (!uid) {
      setInspectedProfile(null);
      return;
    }
    setInspectLoading(true);
    try {
      const prof = await apiFetch<any>(`/admin/org/users/${encodeURIComponent(uid)}/profile`);
      setInspectedProfile(prof);
    } catch (err: any) {
      setInspectedProfile(null);
      flash("err", err.message || "Failed loading effective user profile");
    } finally {
      setInspectLoading(false);
    }
  }, [flash]);

  useEffect(() => {
    if (tab === "access" && inspectUserId) {
      void loadUserProfile(inspectUserId);
    }
  }, [tab, inspectUserId, loadUserProfile]);

  const openAccessInspector = (uid: string) => {
    setInspectUserId(uid);
    setTestAuthzResult(null);
    switchTab("access");
  };

  const submitNewOrgUnit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/admin/org/org-units", {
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
      setShowOrgModal(false);
      setOrgForm({ code: "", name: "", nodeType: "TEAM", parentId: "", legalEntityId: "", regionCode: "EMEA", timezone: "Europe/London", defaultBarrierTags: "" });
      flash("ok", "Org unit created and closure table rebuilt.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleOrgActive = async (ou: any) => {
    try {
      await apiFetch(`/admin/org/org-units/${ou.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !ou.active }),
      });
      flash("ok", `${ou.code} marked ${!ou.active ? "active" : "inactive"}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEditOrg = (ou: any) => {
    setEditingOrg(ou);
    setEditOrgForm({
      name: ou.name || "",
      parentId: ou.parentId || "",
      legalEntityId: ou.legalEntityId || "",
      regionCode: ou.regionCode || "",
      timezone: ou.timezone || "UTC",
      defaultBarrierTags: formatTags(ou.defaultBarrierTags),
      active: Boolean(ou.active),
    });
  };

  const submitEditOrgUnit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingOrg) return;
    try {
      await apiFetch(`/admin/org/org-units/${editingOrg.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editOrgForm.name,
          parentId: editOrgForm.parentId || null,
          legalEntityId: editOrgForm.legalEntityId || null,
          regionCode: editOrgForm.regionCode || null,
          timezone: editOrgForm.timezone || "UTC",
          defaultBarrierTags: parseTags(editOrgForm.defaultBarrierTags),
          active: editOrgForm.active,
        }),
      });
      setEditingOrg(null);
      flash("ok", `Updated org unit ${editingOrg.code}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEditTeam = (t: any) => {
    setEditingTeam(t);
    setEditTeamForm({
      name: t.name || "",
      orgUnitId: t.orgUnitId || "",
      managerUserId: t.managerUserId || "",
      active: Boolean(t.active),
    });
  };

  const submitEditTeam = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingTeam) return;
    try {
      await apiFetch(`/admin/org/teams/${editingTeam.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editTeamForm.name,
          orgUnitId: editTeamForm.orgUnitId,
          managerUserId: editTeamForm.managerUserId || null,
          active: editTeamForm.active,
        }),
      });
      setEditingTeam(null);
      flash("ok", `Updated team ${editingTeam.code}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEditQueue = (q: any) => {
    setEditingQueue(q);
    setEditQueueForm({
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

  const submitEditQueue = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingQueue) return;
    try {
      await apiFetch(`/admin/org/queues/${editingQueue.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editQueueForm.name,
          teamId: editQueueForm.teamId,
          orgUnitId: editQueueForm.orgUnitId,
          legalEntityId: editQueueForm.legalEntityId || null,
          regionCode: editQueueForm.regionCode || null,
          acceptanceMode: editQueueForm.acceptanceMode,
          assignmentMode: editQueueForm.assignmentMode,
          businessCalendarCode: editQueueForm.businessCalendarCode,
          maxSensitivityTier: editQueueForm.maxSensitivityTier,
          clearedBarrierTags: parseTags(editQueueForm.clearedBarrierTags),
          active: editQueueForm.active,
        }),
      });
      setEditingQueue(null);
      flash("ok", `Updated queue ${editingQueue.code}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitNewUser = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiFetch<any>("/admin/org/users", {
        method: "POST",
        body: JSON.stringify({
          displayName: userForm.displayName,
          email: userForm.email,
          employeeId: userForm.employeeId || null,
          primaryOrgUnitId: userForm.primaryOrgUnitId || orgUnits[0]?.id,
        }),
      });
      setShowUserModal(false);
      setUserForm({ displayName: "", email: "", employeeId: "", primaryOrgUnitId: "" });
      flash("ok", `Created user ${created.displayName} (${created.email}).`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openEditUser = (u: any) => {
    setEditingUser(u);
    setEditUserForm({
      displayName: u.displayName || "",
      email: u.email || "",
      employeeId: u.employeeId || "",
      primaryOrgUnitId: u.orgUnitId || "",
      active: Boolean(u.active),
    });
  };

  const submitEditUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingUser) return;
    try {
      const updated = await apiFetch<any>(`/admin/org/users/${editingUser.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          displayName: editUserForm.displayName,
          email: editUserForm.email,
          employeeId: editUserForm.employeeId || null,
          primaryOrgUnitId: editUserForm.primaryOrgUnitId,
          active: editUserForm.active,
        }),
      });
      setEditingUser(null);
      flash("ok", `Updated ${updated.displayName} (policy epoch ${updated.policyEpoch}).`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleUserActive = async (u: any) => {
    try {
      const updated = await apiFetch<any>(`/admin/org/users/${u.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !u.active }),
      });
      flash("ok", `${updated.displayName} marked ${updated.active ? "active" : "inactive"}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitNewTeam = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiFetch<any>("/admin/org/teams", {
        method: "POST",
        body: JSON.stringify({
          code: teamForm.code,
          name: teamForm.name,
          orgUnitId: teamForm.orgUnitId || orgUnits[0]?.id,
          managerUserId: teamForm.managerUserId || null,
        }),
      });
      setShowTeamModal(false);
      setTeamForm({ code: "", name: "", orgUnitId: "", managerUserId: "" });
      setSelectedTeamId(created.id);
      flash("ok", `Created team ${created.code}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const addTeamMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTeam) return;
    try {
      await apiFetch(`/admin/org/teams/${selectedTeam.id}/members`, {
        method: "POST",
        body: JSON.stringify(memberForm),
      });
      flash("ok", "Team membership saved.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const removeTeamMember = async (teamId: string, userId: string) => {
    try {
      await apiFetch(`/admin/org/teams/${teamId}/members/${userId}`, { method: "DELETE" });
      flash("ok", "Member removed from team.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitNewQueue = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiFetch<any>("/admin/org/queues", {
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
          businessCalendarCode: queueForm.businessCalendarCode || calendarOptions[0]?.value || "GLOBAL",
          maxSensitivityTier: queueForm.maxSensitivityTier,
          clearedBarrierTags: parseTags(queueForm.clearedBarrierTags),
        }),
      });
      setShowQueueModal(false);
      setQueueForm({
        code: "", name: "", teamId: "", orgUnitId: "", legalEntityId: "", regionCode: "EMEA",
        acceptanceMode: "DIRECT", assignmentMode: "PULL", businessCalendarCode: calendarOptions[0]?.value || "TARGET2",
        maxSensitivityTier: "CONFIDENTIAL", clearedBarrierTags: "",
      });
      flash("ok", `Created queue ${created.code}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleQueueMode = async (q: any, patch: Record<string, any>) => {
    try {
      await apiFetch(`/admin/org/queues/${q.id}`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      });
      flash("ok", `Updated queue ${q.code}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const addQueueGrant = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/admin/org/queue-grants", {
        method: "POST",
        body: JSON.stringify(grantForm),
      });
      flash("ok", "Queue access grant added.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const revokeQueueGrant = async (grantId: string) => {
    try {
      await apiFetch(`/admin/org/queue-grants/${grantId}`, { method: "DELETE" });
      flash("ok", "Queue access grant revoked.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const pickRole = (r: any) => {
    setSelectedRoleId(r.id);
    setEditingRoleName(r.name);
    setEditingRolePerms(r.permissions ?? []);
  };

  const toggleRolePerm = (perm: string) => {
    setEditingRolePerms((prev) => (prev.includes(perm) ? prev.filter((x) => x !== perm) : [...prev, perm]));
  };

  const saveRole = async () => {
    if (!selectedRole) return;
    try {
      await apiFetch(`/admin/org/roles/${selectedRole.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: editingRoleName, permissions: editingRolePerms }),
      });
      flash("ok", `Saved role ${selectedRole.code} and invalidated PDP cache.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitNewRole = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiFetch<any>("/admin/org/roles", {
        method: "POST",
        body: JSON.stringify({ code: newRoleForm.code, name: newRoleForm.name, permissions: [] }),
      });
      setShowRoleModal(false);
      setNewRoleForm({ code: "", name: "" });
      pickRole(created);
      flash("ok", `Created role ${created.code}.`);
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const deleteRole = async (r: any) => {
    try {
      await apiFetch(`/admin/org/roles/${r.id}`, { method: "DELETE" });
      flash("ok", `Deleted role ${r.code}.`);
      setSelectedRoleId("");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const addRoleAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/admin/org/role-assignments", {
        method: "POST",
        body: JSON.stringify({
          ...assignForm,
          scopeOrgUnitId: assignForm.scopeOrgUnitId || null,
          allowedLegalEntities: assignForm.allowedLegalEntities,
        }),
      });
      setAssignForm((f) => ({ ...f, allowedLegalEntities: [] }));
      flash("ok", "Role assigned and user policy epoch bumped.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleAssignLe = (leId: string) => {
    setAssignForm((f) => ({
      ...f,
      allowedLegalEntities: f.allowedLegalEntities.includes(leId)
        ? f.allowedLegalEntities.filter((x) => x !== leId)
        : [...f.allowedLegalEntities, leId],
    }));
  };

  const revokeRoleAssignment = async (id: string) => {
    try {
      await apiFetch(`/admin/org/role-assignments/${id}`, { method: "DELETE" });
      flash("ok", "Role assignment revoked.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitDelegation = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const payload: Record<string, any> = {
        delegatorUserId: delegForm.delegatorUserId,
        delegateUserId: delegForm.delegateUserId,
        scopeType: delegForm.scopeType,
        reason: delegForm.reason,
        validUntil: new Date(delegForm.validUntil).toISOString(),
      };
      if (delegForm.validFrom) payload.validFrom = new Date(delegForm.validFrom).toISOString();
      await apiFetch("/admin/org/delegations", { method: "POST", body: JSON.stringify(payload) });
      flash("ok", "Acting-as delegation created.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitBarrierClearance = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const payload: Record<string, any> = {
        userId: barrierForm.userId,
        barrierCode: barrierForm.barrierCode,
        justification: barrierForm.justification,
      };
      if (barrierForm.validUntil) payload.validUntil = new Date(barrierForm.validUntil).toISOString();
      await apiFetch("/admin/org/barrier-clearances", { method: "POST", body: JSON.stringify(payload) });
      setBarrierForm((f) => ({ ...f, barrierCode: "", justification: "", validUntil: "" }));
      flash("ok", "Barrier clearance granted and PDP cache invalidated.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const revokeBarrierClearance = async (id: string) => {
    try {
      await apiFetch(`/admin/org/barrier-clearances/${id}/revoke`, { method: "POST" });
      flash("ok", "Barrier clearance revoked.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const runAuthzTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inspectUserId) return;
    try {
      const resource: Record<string, any> = { type: testAuthzForm.resourceType };
      if (testAuthzForm.ownerQueueId) resource.ownerQueueId = testAuthzForm.ownerQueueId;
      if (testAuthzForm.ownerOrgId) resource.ownerOrgId = testAuthzForm.ownerOrgId;
      if (testAuthzForm.legalEntityId) resource.legalEntityId = testAuthzForm.legalEntityId;
      const btags = parseTags(testAuthzForm.barrierTags);
      if (btags.length > 0) resource.barrierTags = btags;
      const makers = testAuthzForm.makerUserIds.split(",").map((s) => s.trim()).filter(Boolean);
      if (makers.length > 0) resource.makerUserIds = makers;
      const res = await apiFetch<any>("/admin/org/authz/check", {
        method: "POST",
        body: JSON.stringify({
          actorUserId: inspectUserId,
          onBehalfOfUserId: testAuthzForm.onBehalfOfUserId || null,
          permission: testAuthzForm.permission,
          resource,
        }),
      });
      setTestAuthzResult(res);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const revokeDelegation = async (id: string) => {
    try {
      await apiFetch(`/admin/org/delegations/${id}/revoke`, { method: "POST" });
      flash("ok", "Delegation revoked.");
      await loadAll();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  return (
    <div>
      <div className="tabs" style={{ marginBottom: 14 }}>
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
        <div className="card">
          <div className="row-between" style={{ marginBottom: 12 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15 }}>Organization Hierarchy (Closure-Backed)</h3>
              <div className="muted" style={{ fontSize: 12 }}>
                Changes automatically rebuild `org_unit_closure` and invalidate PDP Redis caches.
              </div>
            </div>
            <button className="btn btn-primary btn-sm" onClick={() => setShowOrgModal(true)}>
              <Plus size={14} /> New Org Unit
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Name</th><th>Code</th><th>Type</th><th>Legal Entity</th><th>Region</th><th>Barriers</th><th>Timezone</th><th>Status</th><th>Action</th>
                </tr>
              </thead>
              <tbody>
                {indentedOrgs.map((ou) => (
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
                        ? ou.defaultBarrierTags.map((b: string) => <span key={b} className="badge badge-warn" style={{ marginRight: 3 }}>{b}</span>)
                        : <span className="muted">—</span>}
                    </td>
                    <td className="mono">{ou.timezone}</td>
                    <td><span className={`badge ${ou.active ? "badge-ok" : "badge-err"}`}>{ou.active ? "ACTIVE" : "INACTIVE"}</span></td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        <button className="btn btn-ghost btn-sm" onClick={() => openEditOrg(ou)}>
                          <Pencil size={12} /> Edit
                        </button>
                        <button className="btn btn-ghost btn-sm" onClick={() => void toggleOrgActive(ou)}>
                          {ou.active ? "Deactivate" : "Activate"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!loading && tab === "teams" && (
        <div className="split">
          <div className="card">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <h4 className="section-title" style={{ margin: 0 }}>Teams</h4>
              <button className="btn btn-primary btn-sm" onClick={() => setShowTeamModal(true)}>
                <Plus size={14} /> New Team
              </button>
            </div>
            {teams.map((t) => (
              <div
                key={t.id}
                className="task-item row-between clickable"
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
                  <button className="btn btn-ghost btn-sm" onClick={() => openEditTeam(selectedTeam)}>
                    <Pencil size={13} /> Edit Team
                  </button>
                </div>
                <form className="row" style={{ marginBottom: 12 }} onSubmit={addTeamMember}>
                  <select className="input input-sm" value={memberForm.userId} onChange={(e) => setMemberForm({ ...memberForm, userId: e.target.value })}>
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
                    {selectedTeam.members.map((m: any) => (
                      <tr key={m.userId}>
                        <td><strong>{m.displayName}</strong><div className="muted" style={{ fontSize: 11 }}>{m.email}</div></td>
                        <td><span className="badge badge-info">{m.memberRole}</span></td>
                        <td>{m.isPrimary ? <span className="badge badge-ok">Yes</span> : "—"}</td>
                        <td style={{ textAlign: "right" }}>
                          <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void removeTeamMember(selectedTeam.id, m.userId)}>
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
        </div>
      )}

      {!loading && tab === "queues" && (
        <>
          <div className="card">
            <div className="row-between" style={{ marginBottom: 12 }}>
              <h3 style={{ margin: 0, fontSize: 15 }}>Work Queues</h3>
              <button className="btn btn-primary btn-sm" onClick={() => setShowQueueModal(true)}>
                <Plus size={14} /> New Queue
              </button>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr><th>Code</th><th>Name</th><th>Team</th><th>LE / Region</th><th>Max Sens.</th><th>Acceptance</th><th>Calendar</th><th>Status</th><th>Actions</th></tr>
                </thead>
                <tbody>
                  {queues.map((q) => (
                    <tr key={q.id}>
                      <td className="mono">{q.code}</td>
                      <td>
                        <strong>{q.name}</strong>
                        {(q.clearedBarrierTags ?? []).length > 0 && (
                          <div style={{ marginTop: 2 }}>
                            {q.clearedBarrierTags.map((b: string) => <span key={b} className="badge badge-warn" style={{ marginRight: 3, fontSize: 10 }}>{b}</span>)}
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
                          onChange={(e) => void toggleQueueMode(q, { acceptanceMode: e.target.value })}
                        >
                          <option value="DIRECT">DIRECT</option>
                          <option value="ACCEPT_REQUIRED">ACCEPT_REQUIRED</option>
                        </select>
                      </td>
                      <td>
                        <select
                          className="input input-sm"
                          style={{ maxWidth: 130 }}
                          value={q.businessCalendarCode}
                          onChange={(e) => void toggleQueueMode(q, { businessCalendarCode: e.target.value })}
                        >
                          {calendarOptions.map((c) => <option key={c.value} value={c.value}>{c.value}</option>)}
                          {!calendarOptions.some((c) => c.value === q.businessCalendarCode) && (
                            <option value={q.businessCalendarCode}>{q.businessCalendarCode}</option>
                          )}
                        </select>
                      </td>
                      <td><span className={`badge ${q.active ? "badge-ok" : "badge-err"}`}>{q.active ? "ACTIVE" : "INACTIVE"}</span></td>
                      <td>
                        <div className="row" style={{ gap: 4 }}>
                          <button className="btn btn-ghost btn-sm" onClick={() => openEditQueue(q)}>
                            <Pencil size={12} /> Edit
                          </button>
                          <button className="btn btn-ghost btn-sm" onClick={() => void toggleQueueMode(q, { active: !q.active })}>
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
            <form className="row" style={{ marginBottom: 12, flexWrap: "wrap" }} onSubmit={addQueueGrant}>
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
                      <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revokeQueueGrant(g.id)}>
                        <Trash2 size={13} /> Revoke
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {!loading && tab === "users" && (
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
                setShowUserModal(true);
              }}
            >
              <Plus size={14} /> New User
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Name</th><th>Email</th><th>Employee ID</th><th>Org Unit</th><th>Roles</th><th>Epoch</th><th>Status</th><th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td><strong>{u.displayName}</strong></td>
                    <td className="mono">{u.email}</td>
                    <td className="mono">{u.employeeId || "—"}</td>
                    <td className="mono">{u.orgUnitCode}</td>
                    <td>
                      <div className="row" style={{ gap: 4, flexWrap: "wrap" }}>
                        {(u.roleCodes ?? []).length > 0
                          ? u.roleCodes.map((rc: string) => <span key={rc} className="badge badge-info">{rc}</span>)
                          : <span className="muted" style={{ fontSize: 11 }}>No roles</span>}
                      </div>
                    </td>
                    <td className="mono">{u.policyEpoch}</td>
                    <td>
                      <span className={`badge ${u.active ? "badge-ok" : "badge-err"}`}>{u.active ? "ACTIVE" : "INACTIVE"}</span>
                    </td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        <button className="btn btn-ghost btn-sm" onClick={() => openAccessInspector(u.id)} title="Inspect effective permissions">
                          <Search size={12} /> Inspect
                        </button>
                        <button className="btn btn-ghost btn-sm" onClick={() => openEditUser(u)}>
                          <Pencil size={12} /> Edit
                        </button>
                        <button className="btn btn-ghost btn-sm" onClick={() => void toggleUserActive(u)}>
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
        </div>
      )}

      {!loading && tab === "roles" && (
        <>
          <div className="split">
            <div className="card">
              <div className="row-between" style={{ marginBottom: 10 }}>
                <h4 className="section-title" style={{ margin: 0 }}>Roles</h4>
                <button className="btn btn-primary btn-sm" onClick={() => setShowRoleModal(true)}>
                  <Plus size={14} /> New Role
                </button>
              </div>
              {roles.map((r) => (
                <div
                  key={r.id}
                  className="task-item row-between clickable"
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
                    <div className="field" style={{ flex: 1, marginRight: 12 }}>
                      <label className="field-label">Role Name (<span className="mono">{selectedRole.code}</span>)</label>
                      <input className="input input-sm" value={editingRoleName} onChange={(e) => setEditingRoleName(e.target.value)} />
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
                      <div key={grp} style={{ border: "1px solid #edf1f6", borderRadius: 8, padding: 10 }}>
                        <div style={{ fontWeight: 600, fontSize: 12, textTransform: "uppercase", marginBottom: 6, color: "#475569" }}>{grp}</div>
                        {perms.map((p) => (
                          <label key={p} className="row" style={{ fontSize: 12, marginBottom: 4, cursor: "pointer" }}>
                            <input type="checkbox" checked={editingRolePerms.includes(p)} onChange={() => toggleRolePerm(p)} />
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
            <form className="row" style={{ marginBottom: 12, flexWrap: "wrap" }} onSubmit={addRoleAssignment}>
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
                      onChange={() => toggleAssignLe(le.id)}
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
                        ? a.allowedLegalEntityCodes.map((c: string) => <span key={c} className="badge" style={{ marginRight: 3 }}>{c}</span>)
                        : <span className="muted" style={{ fontSize: 11 }}>All LEs</span>}
                    </td>
                    <td style={{ textAlign: "right" }}>
                      <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revokeRoleAssignment(a.id)}>
                        <Trash2 size={13} /> Revoke
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {!loading && tab === "barriers" && (
        <div className="card">
          <div className="row-between" style={{ marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15 }}>Information Barrier Clearances</h3>
              <div className="muted" style={{ fontSize: 12 }}>
                Wall-cross / deal-team clearances in <span className="mono">user_barrier_clearances</span>. Active enforcement follows <span className="mono">ENABLE_INFORMATION_BARRIERS</span>.
              </div>
            </div>
          </div>
          <form className="form-grid cols-2" style={{ marginBottom: 14, alignItems: "end" }} onSubmit={submitBarrierClearance}>
            <div className="field">
              <label className="field-label">User *</label>
              <select className="input input-sm" value={barrierForm.userId} onChange={(e) => setBarrierForm({ ...barrierForm, userId: e.target.value })}>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName} ({u.email})</option>)}
              </select>
            </div>
            <div className="field">
              <label className="field-label">Barrier Code *</label>
              <input className="input input-sm mono" required value={barrierForm.barrierCode} onChange={(e) => setBarrierForm({ ...barrierForm, barrierCode: e.target.value })} placeholder="MNPI_PROJECT_ATLAS" />
            </div>
            <div className="field">
              <label className="field-label">Justification *</label>
              <input className="input input-sm" required minLength={5} value={barrierForm.justification} onChange={(e) => setBarrierForm({ ...barrierForm, justification: e.target.value })} placeholder="Compliance wall-cross ticket #WC-2026-041" />
            </div>
            <div className="row" style={{ gap: 8, alignItems: "flex-end" }}>
              <div className="field" style={{ flex: 1 }}>
                <label className="field-label">Valid Until (optional)</label>
                <input className="input input-sm" type="datetime-local" value={barrierForm.validUntil} onChange={(e) => setBarrierForm({ ...barrierForm, validUntil: e.target.value })} />
              </div>
              <button type="submit" className="btn btn-primary btn-sm"><Plus size={13} /> Grant Clearance</button>
            </div>
          </form>

          <table className="data-table">
            <thead><tr><th>User</th><th>Barrier Code</th><th>Justification</th><th>Expires</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {barriers.map((b) => (
                <tr key={b.id}>
                  <td><strong>{b.displayName}</strong><div className="muted" style={{ fontSize: 11 }}>{b.email}</div></td>
                  <td><span className="badge badge-warn mono">{b.barrierCode}</span></td>
                  <td>{b.justification}</td>
                  <td style={{ fontSize: 11.5 }}>{b.validUntil ? new Date(b.validUntil).toLocaleString() : "No expiry"}</td>
                  <td><span className={`badge ${b.status === "ACTIVE" ? "badge-ok" : "badge-err"}`}>{b.status}</span></td>
                  <td style={{ textAlign: "right" }}>
                    {b.status === "ACTIVE" && (
                      <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revokeBarrierClearance(b.id)}>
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
      )}

      {!loading && tab === "delegations" && (
        <div className="card">
          <h3 style={{ marginTop: 0, fontSize: 15 }}>Out-of-Office &amp; Acting-As Delegations</h3>
          <form className="form-grid cols-3" style={{ marginBottom: 14, alignItems: "end" }} onSubmit={submitDelegation}>
            <div className="field">
              <label className="field-label">Delegator (Away)</label>
              <select className="input input-sm" value={delegForm.delegatorUserId} onChange={(e) => setDelegForm({ ...delegForm, delegatorUserId: e.target.value })}>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
              </select>
            </div>
            <div className="field">
              <label className="field-label">Delegate (Acting-As)</label>
              <select className="input input-sm" value={delegForm.delegateUserId} onChange={(e) => setDelegForm({ ...delegForm, delegateUserId: e.target.value })}>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
              </select>
            </div>
            <div className="field">
              <label className="field-label">Scope</label>
              <select className="input input-sm" value={delegForm.scopeType} onChange={(e) => setDelegForm({ ...delegForm, scopeType: e.target.value })}>
                <option value="ALL">ALL</option>
                <option value="QUEUE">QUEUE</option>
                <option value="APPROVALS">APPROVALS</option>
              </select>
            </div>
            <div className="field">
              <label className="field-label">Valid From (optional — leave blank for now)</label>
              <input className="input input-sm" type="datetime-local" value={delegForm.validFrom} onChange={(e) => setDelegForm({ ...delegForm, validFrom: e.target.value })} />
            </div>
            <div className="field">
              <label className="field-label">Valid Until *</label>
              <input className="input input-sm" type="datetime-local" required value={delegForm.validUntil} onChange={(e) => setDelegForm({ ...delegForm, validUntil: e.target.value })} />
            </div>
            <div className="field">
              <label className="field-label">Reason</label>
              <input className="input input-sm" placeholder="Annual leave / desk coverage" value={delegForm.reason} onChange={(e) => setDelegForm({ ...delegForm, reason: e.target.value })} />
            </div>
            <div>
              <button type="submit" className="btn btn-primary btn-sm"><Plus size={13} /> Create Delegation</button>
            </div>
          </form>

          <table className="data-table">
            <thead><tr><th>Delegator</th><th>Delegate</th><th>Scope</th><th>Window</th><th>Reason</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {delegations.map((d) => (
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
                      <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void revokeDelegation(d.id)}>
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
      )}

      {!loading && tab === "access" && (
        <div className="split">
          <div className="card">
            <div className="row-between" style={{ marginBottom: 12 }}>
              <h4 className="section-title" style={{ margin: 0 }}>Effective Access Inspector</h4>
              <select className="input input-sm" style={{ maxWidth: 260 }} value={inspectUserId} onChange={(e) => { setInspectUserId(e.target.value); setTestAuthzResult(null); }}>
                {users.map((u) => <option key={u.id} value={u.id}>{u.displayName} ({u.orgUnitCode})</option>)}
              </select>
            </div>
            {inspectLoading && <div className="muted">Resolving PDP entitlement profile…</div>}
            {!inspectLoading && inspectedProfile && (
              <div style={{ display: "grid", gap: 10, fontSize: 12.5 }}>
                <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                  <span className="badge badge-info">Epoch {inspectedProfile.policyEpoch}</span>
                  <span className="badge">{inspectedProfile.orgUnit?.code}</span>
                  <span className={`badge ${inspectedProfile.informationBarriersEnabled ? "badge-warn" : ""}`}>
                    Barriers: {inspectedProfile.informationBarriersEnabled ? "ENFORCED" : "DEFERRED (Phase 2)"}
                  </span>
                </div>
                <div><strong>Roles:</strong> {(inspectedProfile.roleCodes ?? []).join(", ") || "None"}</div>
                <div>
                  <strong>Teams:</strong>{" "}
                  {(inspectedProfile.teams ?? []).length > 0
                    ? inspectedProfile.teams.map((t: any) => `${t.code} (${t.role})`).join(", ")
                    : "None"}
                </div>
                <div>
                  <strong>Queues:</strong>{" "}
                  {(inspectedProfile.queues ?? []).length > 0
                    ? inspectedProfile.queues.map((q: any) => `${q.code} (${q.role})`).join(", ")
                    : "None"}
                </div>
                <div>
                  <strong>Closure-Expanded Allowed Org Units ({(inspectedProfile.allowedOrgIds ?? []).length}):</strong>
                  <div className="row" style={{ gap: 4, flexWrap: "wrap", marginTop: 4 }}>
                    {(inspectedProfile.allowedOrgIds ?? []).map((id: string) => (
                      <span key={id} className="badge mono" style={{ fontSize: 10.5 }}>{orgById.get(id)?.code || id}</span>
                    ))}
                  </div>
                </div>
                <div>
                  <strong>Cleared Barrier Tags:</strong>{" "}
                  {(inspectedProfile.clearedBarrierTags ?? []).length > 0
                    ? inspectedProfile.clearedBarrierTags.map((b: string) => <span key={b} className="badge badge-warn mono" style={{ marginRight: 4 }}>{b}</span>)
                    : <span className="muted">None</span>}
                </div>
                {Object.keys(inspectedProfile.restrictedPermissionLegalEntities ?? {}).length > 0 && (
                  <div>
                    <strong>Legal Entity Restrictions:</strong>
                    <div className="mono" style={{ fontSize: 11, marginTop: 4 }}>
                      {Object.entries(inspectedProfile.restrictedPermissionLegalEntities).map(([p, les]: [string, any]) => (
                        <div key={p}>{p}: {(les ?? []).map((id: string) => orgById.get(id)?.code || id).join(", ")}</div>
                      ))}
                    </div>
                  </div>
                )}
                <div>
                  <strong>Effective Permissions ({(inspectedProfile.permissions ?? []).length}):</strong>
                  <div className="row" style={{ gap: 4, flexWrap: "wrap", marginTop: 4 }}>
                    {(inspectedProfile.permissions ?? []).map((p: string) => (
                      <span key={p} className="badge badge-ok mono" style={{ fontSize: 10 }}>{p}</span>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="card">
            <h4 className="section-title" style={{ marginTop: 0 }}>Dry-Run Authz Check (&ldquo;Why Allowed / Denied?&rdquo;)</h4>
            <form onSubmit={runAuthzTest} style={{ display: "grid", gap: 10 }}>
              <div className="form-grid cols-2">
                <div className="field">
                  <label className="field-label">Permission</label>
                  <select className="input input-sm mono" value={testAuthzForm.permission} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, permission: e.target.value })}>
                    {availablePerms.map((p) => <option key={p} value={p}>{p}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Resource Type</label>
                  <select className="input input-sm" value={testAuthzForm.resourceType} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, resourceType: e.target.value })}>
                    {["REQUEST", "TASK", "DOCUMENT", "CATALOG", "AUDIT", "CUSTOMER", "PRODUCT"].map((t) => <option key={t} value={t}>{t}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2">
                <div className="field">
                  <label className="field-label">On Behalf Of (Delegation check)</label>
                  <select className="input input-sm" value={testAuthzForm.onBehalfOfUserId} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, onBehalfOfUserId: e.target.value })}>
                    <option value="">(Direct actor)</option>
                    {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Resource Legal Entity</label>
                  <select className="input input-sm" value={testAuthzForm.legalEntityId} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, legalEntityId: e.target.value })}>
                    <option value="">(None / Any)</option>
                    {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2">
                <div className="field">
                  <label className="field-label">Owner Queue</label>
                  <select className="input input-sm" value={testAuthzForm.ownerQueueId} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, ownerQueueId: e.target.value })}>
                    <option value="">(None)</option>
                    {queues.map((q) => <option key={q.id} value={q.id}>{q.code}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Owner Org Unit</label>
                  <select className="input input-sm" value={testAuthzForm.ownerOrgId} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, ownerOrgId: e.target.value })}>
                    <option value="">(None)</option>
                    {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2">
                <div className="field">
                  <label className="field-label">Barrier Tags (comma-sep.)</label>
                  <input className="input input-sm mono" placeholder="MNPI_PROJECT_ATLAS" value={testAuthzForm.barrierTags} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, barrierTags: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Maker User IDs (SoD test)</label>
                  <input className="input input-sm mono" placeholder="uuid, uuid" value={testAuthzForm.makerUserIds} onChange={(e) => setTestAuthzForm({ ...testAuthzForm, makerUserIds: e.target.value })} />
                </div>
              </div>
              <div>
                <button type="submit" className="btn btn-primary btn-sm"><Search size={13} /> Evaluate Decision</button>
              </div>
            </form>

            {testAuthzResult && (
              <div className={`banner ${testAuthzResult.allowed ? "banner-ok" : "banner-err"}`} style={{ marginTop: 12 }}>
                {testAuthzResult.allowed ? <ShieldCheck size={16} /> : <ShieldAlert size={16} />}
                <div>
                  <strong>{testAuthzResult.allowed ? "ALLOWED" : "DENIED"}</strong>{" "}
                  <span className="badge mono">{testAuthzResult.decisionCode}</span>{" "}
                  <span className="badge">epoch {testAuthzResult.policyEpoch}</span>
                  {(testAuthzResult.maskedFields ?? []).length > 0 && (
                    <div style={{ fontSize: 11.5, marginTop: 4 }}>
                      Masked fields: <span className="mono">{testAuthzResult.maskedFields.join(", ")}</span>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {showOrgModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>New Organization Unit</h3>
            <form onSubmit={submitNewOrgUnit}>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Code *</label>
                  <input className="input" required value={orgForm.code} onChange={(e) => setOrgForm({ ...orgForm, code: e.target.value })} placeholder="APAC_BO_SSI" />
                </div>
                <div className="field">
                  <label className="field-label">Node Type</label>
                  <select className="input" value={orgForm.nodeType} onChange={(e) => setOrgForm({ ...orgForm, nodeType: e.target.value })}>
                    {NODE_TYPES.map((nt) => <option key={nt} value={nt}>{nt}</option>)}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Name *</label>
                <input className="input" required value={orgForm.name} onChange={(e) => setOrgForm({ ...orgForm, name: e.target.value })} placeholder="APAC BO SSI Team" />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Parent Org Unit</label>
                  <select className="input" value={orgForm.parentId} onChange={(e) => setOrgForm({ ...orgForm, parentId: e.target.value })}>
                    <option value="">(Root)</option>
                    {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Legal Entity</label>
                  <select className="input" value={orgForm.legalEntityId} onChange={(e) => setOrgForm({ ...orgForm, legalEntityId: e.target.value })}>
                    <option value="">(Auto / None)</option>
                    {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code} — {le.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Region</label>
                  <input className="input" value={orgForm.regionCode} onChange={(e) => setOrgForm({ ...orgForm, regionCode: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Timezone</label>
                  <input className="input" value={orgForm.timezone} onChange={(e) => setOrgForm({ ...orgForm, timezone: e.target.value })} />
                </div>
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label className="field-label">Default Barrier Tags (comma-sep.)</label>
                <input className="input mono" placeholder="MNPI_DEAL_TEAM" value={orgForm.defaultBarrierTags} onChange={(e) => setOrgForm({ ...orgForm, defaultBarrierTags: e.target.value })} />
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowOrgModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Org Unit</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showTeamModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>New Team</h3>
            <form onSubmit={submitNewTeam}>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Code *</label>
                  <input className="input" required value={teamForm.code} onChange={(e) => setTeamForm({ ...teamForm, code: e.target.value })} placeholder="TEAM_APAC_SSI" />
                </div>
                <div className="field">
                  <label className="field-label">Org Unit</label>
                  <select className="input" value={teamForm.orgUnitId || orgUnits[0]?.id || ""} onChange={(e) => setTeamForm({ ...teamForm, orgUnitId: e.target.value })}>
                    {orgUnits.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Team Name *</label>
                <input className="input" required value={teamForm.name} onChange={(e) => setTeamForm({ ...teamForm, name: e.target.value })} />
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label className="field-label">Manager</label>
                <select className="input" value={teamForm.managerUserId} onChange={(e) => setTeamForm({ ...teamForm, managerUserId: e.target.value })}>
                  <option value="">(Unassigned)</option>
                  {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
                </select>
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowTeamModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Team</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showQueueModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>New Work Queue</h3>
            <form onSubmit={submitNewQueue}>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Code *</label>
                  <input className="input" required value={queueForm.code} onChange={(e) => setQueueForm({ ...queueForm, code: e.target.value })} placeholder="BO_SSI_APAC" />
                </div>
                <div className="field">
                  <label className="field-label">Team</label>
                  <select className="input" value={queueForm.teamId || teams[0]?.id || ""} onChange={(e) => setQueueForm({ ...queueForm, teamId: e.target.value })}>
                    {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Queue Name *</label>
                <input className="input" required value={queueForm.name} onChange={(e) => setQueueForm({ ...queueForm, name: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Org Unit</label>
                  <select className="input" value={queueForm.orgUnitId || orgUnits[0]?.id || ""} onChange={(e) => setQueueForm({ ...queueForm, orgUnitId: e.target.value })}>
                    {orgUnits.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Legal Entity</label>
                  <select className="input" value={queueForm.legalEntityId} onChange={(e) => setQueueForm({ ...queueForm, legalEntityId: e.target.value })}>
                    <option value="">(Any)</option>
                    {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Region</label>
                  <input className="input" value={queueForm.regionCode} onChange={(e) => setQueueForm({ ...queueForm, regionCode: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Max Sensitivity Tier</label>
                  <select className="input" value={queueForm.maxSensitivityTier} onChange={(e) => setQueueForm({ ...queueForm, maxSensitivityTier: e.target.value })}>
                    {sensitivityOptions.map((s) => <option key={s.value} value={s.value}>{s.value}</option>)}
                    {!sensitivityOptions.length && <option value="CONFIDENTIAL">CONFIDENTIAL</option>}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Acceptance Mode</label>
                  <select className="input" value={queueForm.acceptanceMode} onChange={(e) => setQueueForm({ ...queueForm, acceptanceMode: e.target.value })}>
                    <option value="DIRECT">DIRECT</option>
                    <option value="ACCEPT_REQUIRED">ACCEPT_REQUIRED</option>
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Business Calendar</label>
                  <select className="input" value={queueForm.businessCalendarCode} onChange={(e) => setQueueForm({ ...queueForm, businessCalendarCode: e.target.value })}>
                    {calendarOptions.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label className="field-label">Cleared Barrier Tags (comma-sep.)</label>
                <input className="input mono" placeholder="MNPI_PROJECT_ATLAS" value={queueForm.clearedBarrierTags} onChange={(e) => setQueueForm({ ...queueForm, clearedBarrierTags: e.target.value })} />
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowQueueModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Queue</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showRoleModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>New Custom Role</h3>
            <form onSubmit={submitNewRole}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Role Code *</label>
                <input className="input" required value={newRoleForm.code} onChange={(e) => setNewRoleForm({ ...newRoleForm, code: e.target.value })} placeholder="RISK_VIEWER" />
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label className="field-label">Role Name *</label>
                <input className="input" required value={newRoleForm.name} onChange={(e) => setNewRoleForm({ ...newRoleForm, name: e.target.value })} placeholder="Risk Surveillance Viewer" />
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowRoleModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Role</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {editingOrg && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>Edit Org Unit (<span className="mono">{editingOrg.code}</span>)</h3>
            <form onSubmit={submitEditOrgUnit}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Name *</label>
                <input className="input" required value={editOrgForm.name} onChange={(e) => setEditOrgForm({ ...editOrgForm, name: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Parent Org Unit</label>
                  <select className="input" value={editOrgForm.parentId} onChange={(e) => setEditOrgForm({ ...editOrgForm, parentId: e.target.value })}>
                    <option value="">(Root)</option>
                    {indentedOrgs
                      .filter((o) => o.id !== editingOrg.id)
                      .map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Legal Entity</label>
                  <select className="input" value={editOrgForm.legalEntityId} onChange={(e) => setEditOrgForm({ ...editOrgForm, legalEntityId: e.target.value })}>
                    <option value="">(None)</option>
                    {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code} — {le.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Region</label>
                  <input className="input" value={editOrgForm.regionCode} onChange={(e) => setEditOrgForm({ ...editOrgForm, regionCode: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Timezone</label>
                  <input className="input" value={editOrgForm.timezone} onChange={(e) => setEditOrgForm({ ...editOrgForm, timezone: e.target.value })} />
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Default Barrier Tags (comma-sep.)</label>
                <input className="input mono" placeholder="MNPI_DEAL_TEAM" value={editOrgForm.defaultBarrierTags} onChange={(e) => setEditOrgForm({ ...editOrgForm, defaultBarrierTags: e.target.value })} />
              </div>
              <label className="row" style={{ fontSize: 13, marginBottom: 14, cursor: "pointer" }}>
                <input type="checkbox" checked={editOrgForm.active} onChange={(e) => setEditOrgForm({ ...editOrgForm, active: e.target.checked })} /> Active
              </label>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setEditingOrg(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Changes</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {editingTeam && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>Edit Team (<span className="mono">{editingTeam.code}</span>)</h3>
            <form onSubmit={submitEditTeam}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Team Name *</label>
                <input className="input" required value={editTeamForm.name} onChange={(e) => setEditTeamForm({ ...editTeamForm, name: e.target.value })} />
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Org Unit</label>
                <select className="input" value={editTeamForm.orgUnitId} onChange={(e) => setEditTeamForm({ ...editTeamForm, orgUnitId: e.target.value })}>
                  {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                </select>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Manager</label>
                <select className="input" value={editTeamForm.managerUserId} onChange={(e) => setEditTeamForm({ ...editTeamForm, managerUserId: e.target.value })}>
                  <option value="">(Unassigned)</option>
                  {users.map((u) => <option key={u.id} value={u.id}>{u.displayName}</option>)}
                </select>
              </div>
              <label className="row" style={{ fontSize: 13, marginBottom: 14, cursor: "pointer" }}>
                <input type="checkbox" checked={editTeamForm.active} onChange={(e) => setEditTeamForm({ ...editTeamForm, active: e.target.checked })} /> Active
              </label>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setEditingTeam(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Changes</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {editingQueue && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>Edit Work Queue (<span className="mono">{editingQueue.code}</span>)</h3>
            <form onSubmit={submitEditQueue}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Queue Name *</label>
                <input className="input" required value={editQueueForm.name} onChange={(e) => setEditQueueForm({ ...editQueueForm, name: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Team</label>
                  <select className="input" value={editQueueForm.teamId} onChange={(e) => setEditQueueForm({ ...editQueueForm, teamId: e.target.value })}>
                    {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Org Unit</label>
                  <select className="input" value={editQueueForm.orgUnitId} onChange={(e) => setEditQueueForm({ ...editQueueForm, orgUnitId: e.target.value })}>
                    {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Region</label>
                  <input className="input" value={editQueueForm.regionCode} onChange={(e) => setEditQueueForm({ ...editQueueForm, regionCode: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Legal Entity</label>
                  <select className="input" value={editQueueForm.legalEntityId} onChange={(e) => setEditQueueForm({ ...editQueueForm, legalEntityId: e.target.value })}>
                    <option value="">(Any)</option>
                    {legalEntities.map((le) => <option key={le.id} value={le.id}>{le.code}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Business Calendar</label>
                  <select className="input" value={editQueueForm.businessCalendarCode} onChange={(e) => setEditQueueForm({ ...editQueueForm, businessCalendarCode: e.target.value })}>
                    {calendarOptions.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                    {!calendarOptions.some((c) => c.value === editQueueForm.businessCalendarCode) && (
                      <option value={editQueueForm.businessCalendarCode}>{editQueueForm.businessCalendarCode}</option>
                    )}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Max Sensitivity Tier</label>
                  <select className="input" value={editQueueForm.maxSensitivityTier} onChange={(e) => setEditQueueForm({ ...editQueueForm, maxSensitivityTier: e.target.value })}>
                    {sensitivityOptions.map((s) => <option key={s.value} value={s.value}>{s.value}</option>)}
                    {!sensitivityOptions.some((s) => s.value === editQueueForm.maxSensitivityTier) && (
                      <option value={editQueueForm.maxSensitivityTier}>{editQueueForm.maxSensitivityTier}</option>
                    )}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Cleared Barrier Tags (comma-sep.)</label>
                <input className="input mono" placeholder="MNPI_PROJECT_ATLAS" value={editQueueForm.clearedBarrierTags} onChange={(e) => setEditQueueForm({ ...editQueueForm, clearedBarrierTags: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Acceptance Mode</label>
                  <select className="input" value={editQueueForm.acceptanceMode} onChange={(e) => setEditQueueForm({ ...editQueueForm, acceptanceMode: e.target.value })}>
                    <option value="DIRECT">DIRECT</option>
                    <option value="ACCEPT_REQUIRED">ACCEPT_REQUIRED</option>
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Assignment Mode</label>
                  <select className="input" value={editQueueForm.assignmentMode} onChange={(e) => setEditQueueForm({ ...editQueueForm, assignmentMode: e.target.value })}>
                    <option value="PULL">PULL</option>
                    <option value="PUSH">PUSH</option>
                    <option value="ROUND_ROBIN">ROUND_ROBIN</option>
                  </select>
                </div>
              </div>
              <label className="row" style={{ fontSize: 13, marginBottom: 14, cursor: "pointer" }}>
                <input type="checkbox" checked={editQueueForm.active} onChange={(e) => setEditQueueForm({ ...editQueueForm, active: e.target.checked })} /> Active
              </label>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setEditingQueue(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Changes</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showUserModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>New Directory User</h3>
            <form onSubmit={submitNewUser}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Display Name *</label>
                <input className="input" required value={userForm.displayName} onChange={(e) => setUserForm({ ...userForm, displayName: e.target.value })} placeholder="Jordan Patel" />
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Email *</label>
                <input className="input" type="email" required value={userForm.email} onChange={(e) => setUserForm({ ...userForm, email: e.target.value })} placeholder="jordan.patel@bank.example" />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 14 }}>
                <div className="field">
                  <label className="field-label">Employee ID</label>
                  <input className="input" value={userForm.employeeId} onChange={(e) => setUserForm({ ...userForm, employeeId: e.target.value })} placeholder="EMP-1042" />
                </div>
                <div className="field">
                  <label className="field-label">Primary Org Unit *</label>
                  <select className="input" required value={userForm.primaryOrgUnitId || orgUnits[0]?.id || ""} onChange={(e) => setUserForm({ ...userForm, primaryOrgUnitId: e.target.value })}>
                    {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowUserModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create User</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {editingUser && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>Edit User</h3>
            <form onSubmit={submitEditUser}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Display Name *</label>
                <input className="input" required value={editUserForm.displayName} onChange={(e) => setEditUserForm({ ...editUserForm, displayName: e.target.value })} />
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Email *</label>
                <input className="input" type="email" required value={editUserForm.email} onChange={(e) => setEditUserForm({ ...editUserForm, email: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Employee ID</label>
                  <input className="input" value={editUserForm.employeeId} onChange={(e) => setEditUserForm({ ...editUserForm, employeeId: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Primary Org Unit *</label>
                  <select className="input" required value={editUserForm.primaryOrgUnitId} onChange={(e) => setEditUserForm({ ...editUserForm, primaryOrgUnitId: e.target.value })}>
                    {indentedOrgs.map((o) => <option key={o.id} value={o.id}>{o.code} — {o.name}</option>)}
                  </select>
                </div>
              </div>
              <label className="row" style={{ fontSize: 13, marginBottom: 14, cursor: "pointer" }}>
                <input type="checkbox" checked={editUserForm.active} onChange={(e) => setEditUserForm({ ...editUserForm, active: e.target.checked })} /> Active
              </label>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setEditingUser(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Changes</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
