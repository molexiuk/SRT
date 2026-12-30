import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  Bell,
  CheckCircle2,
  ClipboardList,
  Clock,
  Download,
  Edit3,
  FileCheck2,
  FileText,
  Flame,
  Inbox,
  Link2,
  Lock,
  LogOut,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  PlusCircle,
  Search,
  Settings2,
  ShieldCheck,
  Sun,
  Trash2,
  Upload,
  Users,
} from "lucide-react";
import { apiFetch, setCsrfToken, sha256Hex } from "./api/client";
import { DynamicFormRenderer } from "./components/dynamic-form/DynamicFormRenderer";
import { FormSchema } from "./components/dynamic-form/astEval";
import { CatalogAdminPage } from "./pages/CatalogAdminPage";
import { ClientUploadPage } from "./pages/ClientUploadPage";
import { DocumentAdminPage } from "./pages/DocumentAdminPage";
import { OrgAdminPage } from "./pages/OrgAdminPage";
import { buildAcceptAttr, formatMimeLabels } from "./utils/fileTypes";

type NavKey = "workbench" | "new" | "tasks" | "audit" | "catalog" | "documents" | "org" | "detail";
type Theme = "light" | "dark";

function readInitialTheme(): Theme {
  try {
    const saved = localStorage.getItem("srt:theme");
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // ignore storage errors
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function readInitialCollapsed(): boolean {
  try {
    return localStorage.getItem("srt:sidebar-collapsed") === "true";
  } catch {
    return false;
  }
}

function initialsOf(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("") || "?";
}

interface UserSession {
  userId: string;
  displayName: string;
  email: string;
  csrfToken: string;
  orgUnit: { code: string; name: string };
  queues: { id: string; code: string; name: string; role: string }[];
  permissions: string[];
}

function getWorkspaceDocTypes(ws: any): { documentType: string; label: string }[] {
  const registry = new Map<string, string>(
    (ws?.documentTypes ?? []).map((dt: any) => [dt.code, dt.label || dt.code])
  );
  const byType = new Map<string, string>();
  for (const d of ws?.pinnedFormSchema?.documentRequirements ?? []) {
    if (d?.documentType) byType.set(d.documentType, d.label || registry.get(d.documentType) || d.documentType);
  }
  for (const t of ws?.workflow?.tasks ?? []) {
    for (const dt of t?.requiredDocumentTypes ?? []) {
      if (dt && !byType.has(dt)) byType.set(dt, registry.get(dt) || dt);
    }
  }
  if (byType.size === 0) {
    return [{ documentType: "SUPPORTING_DOCUMENT", label: registry.get("SUPPORTING_DOCUMENT") || "General Supporting Document" }];
  }
  return [...byType.entries()].map(([documentType, label]) => ({ documentType, label }));
}

function navigateUrl(url: string, mode: "push" | "replace" = "push") {
  const current = `${window.location.pathname}${window.location.search}`;
  if (current === url) return;
  if (mode === "replace") window.history.replaceState({}, "", url);
  else window.history.pushState({}, "", url);
}

function buildWorkbenchUrl(view: string, q: string): string {
  const qs = new URLSearchParams();
  if (view && view !== "my_queues") qs.set("view", view);
  if (q.trim()) qs.set("q", q.trim());
  const s = qs.toString();
  return s ? `/?${s}` : "/";
}

function safeDecode(raw: string): string {
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

function safeHttpUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  try {
    const parsed = new URL(raw, window.location.origin);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function parseAppRoute():
  | { nav: "workbench"; wbView: string; q: string }
  | { nav: "new"; requestTypeCode?: string }
  | { nav: "detail"; requestId: string }
  | { nav: "tasks"; taskTab: string }
  | { nav: "audit" }
  | { nav: "catalog" }
  | { nav: "documents" }
  | { nav: "org" } {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  const qs = new URLSearchParams(window.location.search);
  const mDetail = path.match(/^\/requests\/([^/]+)$/);
  if (mDetail && mDetail[1] !== "new") {
    return { nav: "detail", requestId: safeDecode(mDetail[1]) };
  }
  const mNewType = path.match(/^\/requests\/new\/([^/]+)$/);
  if (mNewType) {
    return { nav: "new", requestTypeCode: safeDecode(mNewType[1]) };
  }
  if (path === "/requests/new") return { nav: "new" };
  if (path === "/tasks") return { nav: "tasks", taskTab: qs.get("tab") || "queue_open" };
  if (path === "/audit") return { nav: "audit" };
  if (path.startsWith("/admin/catalog")) return { nav: "catalog" };
  if (path.startsWith("/admin/documents")) return { nav: "documents" };
  if (path.startsWith("/admin/org")) return { nav: "org" };
  return { nav: "workbench", wbView: qs.get("view") || "my_queues", q: qs.get("q") || "" };
}

export default function App() {
  // Public unauthenticated capability-token route: /upload#<token> (fragment never sent to server)
  if (window.location.pathname === "/upload") {
    const rawHash = window.location.hash.startsWith("#") ? window.location.hash.slice(1) : "";
    return <ClientUploadPage token={safeDecode(rawHash)} />;
  }

  const [session, setSession] = useState<UserSession | null>(null);
  const [personas, setPersonas] = useState<any[]>([]);
  const [booting, setBooting] = useState(true);
  const [nav, setNav] = useState<NavKey>("workbench");
  const [banner, setBanner] = useState<{ kind: "ok" | "err" | "warn"; msg: string } | null>(null);
  const [theme, setTheme] = useState<Theme>(readInitialTheme);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(readInitialCollapsed);
  const [wbPriorityFilter, setWbPriorityFilter] = useState<string>("ALL");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("srt:theme", theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  useEffect(() => {
    try {
      localStorage.setItem("srt:sidebar-collapsed", String(sidebarCollapsed));
    } catch {
      // ignore storage errors
    }
  }, [sidebarCollapsed]);

  // Workbench state
  const [wbView, setWbView] = useState("my_queues");
  const [wbSearch, setWbSearch] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkReassignMode, setBulkReassignMode] = useState(false);
  const [requests, setRequests] = useState<any[]>([]);
  const [selectedReqId, setSelectedReqId] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<any | null>(null);

  // Case editing + optimistic concurrency diff modal
  const [editing, setEditing] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editPriority, setEditPriority] = useState("HIGH");
  const [editValues, setEditValues] = useState<Record<string, any>>({});
  const [conflictDiff, setConflictDiff] = useState<{ rows: { field: string; yours: string; server: string }[]; latest: any } | null>(null);

  // Ad-hoc task modal
  const [showAdhoc, setShowAdhoc] = useState(false);
  const [adhocForm, setAdhocForm] = useState({ title: "", taskType: "ACTION", slaHours: 4, targetQueueId: "" });

  // Notifications & audit verification
  const [showNotifs, setShowNotifs] = useState(false);
  const [notifs, setNotifs] = useState<any[]>([]);
  const [verifyMonth, setVerifyMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [verifyResult, setVerifyResult] = useState<any | null>(null);

  // New intake state
  const [requestTypes, setRequestTypes] = useState<any[]>([]);
  const [intakeBundle, setIntakeBundle] = useState<{ requestType: any; formSchemaVersionId: string; formSchema: FormSchema; defaultLegalEntities: { id: string; name: string }[] } | null>(null);
  const [intakeTitle, setIntakeTitle] = useState("");
  const [intakePriority, setIntakePriority] = useState("HIGH");
  const [intakeLeId, setIntakeLeId] = useState("");
  const [intakeValues, setIntakeValues] = useState<Record<string, any>>({});
  const [intakeErrors, setIntakeErrors] = useState<Record<string, string>>({});

  // Tasks, Audit, Notifications
  const [myTasks, setMyTasks] = useState<any[]>([]);
  const [taskTab, setTaskTab] = useState("queue_open");
  const [auditEvents, setAuditEvents] = useState<any[]>([]);
  const [notifCount, setNotifCount] = useState(0);

  // Modals / Drawers in case workspace
  const [showReassign, setShowReassign] = useState(false);
  const [reassignReasons, setReassignReasons] = useState<{ value: string; label: string }[]>([]);
  const [reassignForm, setReassignForm] = useState({ targetQueueId: "", reasonCode: "", handoffNote: "", taskCascadePolicy: "REASSIGN_OPEN_TASKS" });
  const [createdLinkUrl, setCreatedLinkUrl] = useState<string | null>(null);
  const [commentBody, setCommentBody] = useState("");
  const [commentVis, setCommentVis] = useState<"PUBLIC" | "INTERNAL_OPS">("PUBLIC");
  const [uploadDocType, setUploadDocType] = useState("SUPPORTING_DOCUMENT");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const bootRoutedRef = useRef(false);

  const flash = (kind: "ok" | "err" | "warn", msg: string) => {
    setBanner({ kind, msg });
    setTimeout(() => setBanner(null), 5000);
  };

  const loadBootstrap = useCallback(async () => {
    try {
      const me = await apiFetch<UserSession>("/auth/me");
      setCsrfToken(me.csrfToken);
      apiFetch<{ items: { value: string; label: string }[] }>("/catalog/lookups/reassignment_reason_codes?limit=100")
        .then((res) => {
          const items = res.items ?? [];
          setReassignReasons(items);
          setReassignForm((f) => ({ ...f, reasonCode: f.reasonCode || items[0]?.value || "" }));
        })
        .catch(() => setReassignReasons([]));
      setSession(me);
    } catch {
      setSession(null);
      const p = await apiFetch<{ items: any[] }>("/auth/dev-personas").catch(() => ({ items: [] }));
      setPersonas(p.items);
    } finally {
      setBooting(false);
    }
  }, []);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  const loadWorkbench = useCallback(async (v = wbView, q = wbSearch) => {
    const qs = new URLSearchParams({ view: v });
    if (q.trim()) qs.set("q", q.trim());
    const res = await apiFetch<{ items: any[] }>(`/workbenches/requests?${qs.toString()}`);
    setRequests(res.items);
    setSelectedIds([]);
  }, [wbView, wbSearch]);

  const loadWorkspace = useCallback(async (id: string, historyMode: "push" | "replace" | false = false) => {
    try {
      const ws = await apiFetch<any>(`/requests/${encodeURIComponent(id)}/workspace`);
      setWorkspace(ws);
      setSelectedReqId(ws.request.id);
      setNav("detail");
      setEditing(false);
      setEditTitle(ws.request.title);
      setEditPriority(ws.request.priority);
      setEditValues({ ...(ws.request.payload ?? {}) });
      const docTypes = getWorkspaceDocTypes(ws);
      setUploadDocType((prev) => (docTypes.some((d) => d.documentType === prev) ? prev : docTypes[0].documentType));
      document.title = `${ws.request.requestNumber} · SRT`;
      if (historyMode) navigateUrl(`/requests/${encodeURIComponent(ws.request.id)}`, historyMode);
    } catch (err: any) {
      flash("err", err.message);
      if (historyMode === false && err.status === 404) {
        setNav("workbench");
        navigateUrl("/", "replace");
      }
    }
  }, []);

  const goWorkbench = useCallback(async (v = wbView, q = wbSearch, historyMode: "push" | "replace" | false = false) => {
    setNav("workbench");
    setWbView(v);
    setWbSearch(q);
    document.title = "Queue Workbench · SRT";
    if (historyMode) navigateUrl(buildWorkbenchUrl(v, q), historyMode);
    await loadWorkbench(v, q);
  }, [wbView, wbSearch, loadWorkbench]);

  const openIntake = useCallback(async (historyMode: "push" | "replace" | false = "push") => {
    setNav("new");
    setIntakeBundle(null);
    setIntakeValues({});
    setIntakeErrors({});
    document.title = "New Service Request · SRT";
    if (historyMode) navigateUrl("/requests/new", historyMode);
    const res = await apiFetch<{ items: any[] }>("/catalog/request-types");
    setRequestTypes(res.items);
  }, []);

  const pickRequestType = useCallback(async (code: string, historyMode: "push" | "replace" | false = "push") => {
    const bundle = await apiFetch<any>(`/catalog/request-types/${encodeURIComponent(code)}/intake-bundle`);
    setNav("new");
    setIntakeBundle(bundle);
    setIntakeTitle(`${bundle.requestType.title} — `);
    setIntakeLeId(bundle.defaultLegalEntities[0]?.id ?? "");
    const defaults: Record<string, any> = {};
    for (const f of bundle.formSchema.fields) {
      if (f.defaultValue !== undefined) defaults[f.key] = f.defaultValue;
    }
    setIntakeValues(defaults);
    setIntakeErrors({});
    document.title = `New ${code} · SRT`;
    if (historyMode) navigateUrl(`/requests/new/${encodeURIComponent(code)}`, historyMode);
  }, []);

  const loadTasks = useCallback(async (tab = taskTab, historyMode: "push" | "replace" | false = false) => {
    setTaskTab(tab);
    setNav("tasks");
    document.title = "Tasks & Four-Eyes · SRT";
    if (historyMode) navigateUrl(tab === "queue_open" ? "/tasks" : `/tasks?tab=${encodeURIComponent(tab)}`, historyMode);
    const res = await apiFetch<{ items: any[] }>(`/tasks/my-queue?tab=${encodeURIComponent(tab)}`);
    setMyTasks(res.items);
  }, [taskTab]);

  const loadAudit = useCallback(async (historyMode: "push" | "replace" | false = false) => {
    setNav("audit");
    document.title = "Compliance Audit · SRT";
    if (historyMode) navigateUrl("/audit", historyMode);
    try {
      const res = await apiFetch<{ items: any[] }>("/audit/events");
      setAuditEvents(res.items);
    } catch (err: any) {
      flash("err", err.message);
    }
  }, []);

  const openCatalogAdmin = useCallback((historyMode: "push" | "replace" | false = "push") => {
    setNav("catalog");
    document.title = "Catalog Admin · SRT";
    if (historyMode) navigateUrl("/admin/catalog", historyMode);
  }, []);

  const openDocumentAdmin = useCallback((historyMode: "push" | "replace" | false = "push") => {
    setNav("documents");
    document.title = "Document Admin · SRT";
    if (historyMode) navigateUrl("/admin/documents", historyMode);
  }, []);

  const openOrgAdmin = useCallback((historyMode: "push" | "replace" | false = "push") => {
    setNav("org");
    document.title = "Org & Access Admin · SRT";
    if (historyMode) navigateUrl("/admin/org", historyMode);
  }, []);

  const applyRouteFromUrl = useCallback(async (sess: UserSession) => {
    const route = parseAppRoute();
    if (route.nav === "detail") {
      await loadWorkspace(route.requestId, false);
    } else if (route.nav === "new") {
      await openIntake(false);
      if (route.requestTypeCode) await pickRequestType(route.requestTypeCode, false).catch((e: any) => flash("err", e.message));
    } else if (route.nav === "tasks") {
      await loadTasks(route.taskTab, false);
    } else if (route.nav === "audit" && sess.permissions.includes("audit:log:read")) {
      await loadAudit(false);
    } else if (route.nav === "catalog" && (sess.permissions.includes("catalog:config:author") || sess.permissions.includes("catalog:routing:manage") || sess.permissions.includes("document:type:manage"))) {
      openCatalogAdmin(false);
    } else if (route.nav === "documents" && (sess.permissions.includes("document:type:manage") || sess.permissions.includes("document:file:verify") || sess.permissions.includes("document:file:place_hold"))) {
      openDocumentAdmin(false);
    } else if (route.nav === "org" && sess.permissions.includes("entitlement:org:manage")) {
      openOrgAdmin(false);
    } else {
      await goWorkbench(route.nav === "workbench" ? route.wbView : "my_queues", route.nav === "workbench" ? route.q : "", false);
    }
  }, [loadWorkspace, openIntake, pickRequestType, loadTasks, loadAudit, openCatalogAdmin, openDocumentAdmin, openOrgAdmin, goWorkbench]);

  useEffect(() => {
    if (!session) {
      bootRoutedRef.current = false;
      return;
    }
    if (!bootRoutedRef.current) {
      bootRoutedRef.current = true;
      void applyRouteFromUrl(session);
    }
    const onPopState = () => void applyRouteFromUrl(session);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [session, applyRouteFromUrl]);

  const sseStateRef = useRef({ nav, wbView, wbSearch, selectedReqId, editing, loadWorkbench, loadWorkspace });
  sseStateRef.current = { nav, wbView, wbSearch, selectedReqId, editing, loadWorkbench, loadWorkspace };

  useEffect(() => {
    if (!session) return;
    apiFetch<{ unreadCount: number }>("/notifications").then((n) => setNotifCount(n.unreadCount)).catch(() => {});
    const es = new EventSource("/api/v1/stream", { withCredentials: true });
    es.addEventListener("srt", () => {
      const s = sseStateRef.current;
      if (s.nav === "workbench") void s.loadWorkbench(s.wbView, s.wbSearch);
      if (s.selectedReqId && s.nav === "detail" && !s.editing) void s.loadWorkspace(s.selectedReqId, false);
      apiFetch<{ unreadCount: number }>("/notifications").then((n) => setNotifCount(n.unreadCount)).catch(() => {});
    });
    return () => es.close();
  }, [session]);

  const loginPersona = async (personaId: string) => {
    const res = await apiFetch<UserSession>("/auth/dev-persona", {
      method: "POST",
      body: JSON.stringify({ personaId }),
    });
    setCsrfToken(res.csrfToken);
    bootRoutedRef.current = false;
    setSession(res);
  };

  const logout = async () => {
    await apiFetch("/auth/logout", { method: "POST" });
    setCsrfToken("");
    setSession(null);
    const p = await apiFetch<{ items: any[] }>("/auth/dev-personas").catch(() => ({ items: [] }));
    setPersonas(p.items);
  };

  const submitRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!intakeBundle) return;
    setIntakeErrors({});
    try {
      const created = await apiFetch<any>("/requests", {
        method: "POST",
        body: JSON.stringify({
          requestTypeCode: intakeBundle.requestType.code,
          formSchemaVersionId: intakeBundle.formSchemaVersionId,
          title: intakeTitle,
          priority: intakePriority,
          legalEntityId: intakeLeId,
          payload: intakeValues,
          submit: true,
        }),
      });
      flash("ok", `Submitted ${created.requestNumber} — routed & Temporal workflow initializing.`);
      await loadWorkspace(created.id, "push");
    } catch (err: any) {
      const fErrs: Record<string, string> = {};
      for (const item of err.errors ?? []) fErrs[item.field] = item.message;
      setIntakeErrors(fErrs);
      flash("err", err.message);
    }
  };

  const doTaskAction = async (taskId: string, action: string, body: Record<string, any> = {}) => {
    try {
      await apiFetch(`/tasks/${encodeURIComponent(taskId)}/actions/${encodeURIComponent(action)}`, { method: "POST", body: JSON.stringify(body) });
      flash("ok", `Task action "${action}" completed.`);
      if (selectedReqId) await loadWorkspace(selectedReqId);
      if (nav === "tasks") await loadTasks(taskTab);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const doReassign = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetIds = bulkReassignMode ? selectedIds : selectedReqId ? [selectedReqId] : [];
    if (targetIds.length === 0) return;
    let ok = 0;
    let fail = 0;
    for (const rid of targetIds) {
      try {
        await apiFetch(`/requests/${encodeURIComponent(rid)}/reassign`, { method: "POST", body: JSON.stringify(reassignForm) });
        ok += 1;
      } catch {
        fail += 1;
      }
    }
    setShowReassign(false);
    setBulkReassignMode(false);
    flash(fail ? "warn" : "ok", `Reassigned ${ok} request(s)${fail ? `, ${fail} failed` : ""}.`);
    if (nav === "workbench") await loadWorkbench(wbView, wbSearch);
    else if (selectedReqId) await loadWorkspace(selectedReqId);
  };

  const doBulkClaim = async () => {
    if (selectedIds.length === 0) return;
    let ok = 0;
    let fail = 0;
    for (const rid of selectedIds) {
      try {
        await apiFetch(`/requests/${encodeURIComponent(rid)}/claim`, { method: "POST" });
        ok += 1;
      } catch {
        fail += 1;
      }
    }
    flash(fail ? "warn" : "ok", `Claimed ${ok} request(s)${fail ? `, ${fail} failed` : ""}.`);
    await loadWorkbench(wbView, wbSearch);
  };

  const saveEdit = async () => {
    if (!workspace) return;
    const req = workspace.request;
    const expectedVer = req.rowVersion ?? 1;
    try {
      await apiFetch(`/requests/${encodeURIComponent(req.id)}`, {
        method: "PATCH",
        headers: { "If-Match": `"${expectedVer}"` },
        body: JSON.stringify({ title: editTitle, priority: editPriority, payload: editValues }),
      });
      setEditing(false);
      flash("ok", "Request updated.");
      await loadWorkspace(req.id);
    } catch (err: any) {
      if (err.status === 412) {
        const latest = await apiFetch<any>(`/requests/${encodeURIComponent(req.id)}/workspace`);
        const rows: { field: string; yours: string; server: string }[] = [];
        if (editTitle !== latest.request.title) rows.push({ field: "title", yours: editTitle, server: latest.request.title });
        if (editPriority !== latest.request.priority) rows.push({ field: "priority", yours: editPriority, server: latest.request.priority });
        const keys = new Set([...Object.keys(editValues), ...Object.keys(latest.request.payload ?? {})]);
        keys.forEach((k) => {
          const y = JSON.stringify(editValues[k] ?? null);
          const sv = JSON.stringify(latest.request.payload?.[k] ?? null);
          if (y !== sv) rows.push({ field: k, yours: y, server: sv });
        });
        setConflictDiff({ rows, latest });
        flash("warn", "Version conflict (412): case was updated by another user.");
      } else {
        flash("err", err.message);
      }
    }
  };

  const downloadDoc = async (docId: string) => {
    try {
      const res = await apiFetch<{ downloadUrl: string }>(`/documents/${encodeURIComponent(docId)}/download-url`, { method: "POST" });
      const safe = safeHttpUrl(res.downloadUrl);
      if (!safe) throw new Error("Unsafe download URL returned.");
      window.open(safe, "_blank", "noopener,noreferrer");
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleLegalHold = async (docId: string, nextHold: boolean) => {
    try {
      await apiFetch(`/documents/${encodeURIComponent(docId)}/legal-hold`, {
        method: "POST",
        body: JSON.stringify({ legalHold: nextHold, reason: nextHold ? "Compliance/Ops retention hold" : "Hold released" }),
      });
      flash("ok", nextHold ? "Legal hold placed on document." : "Legal hold released.");
      if (selectedReqId) await loadWorkspace(selectedReqId);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const revokeUploadLink = async (linkId: string) => {
    try {
      await apiFetch(`/upload-links/${encodeURIComponent(linkId)}/revoke`, { method: "POST" });
      flash("ok", "One-time upload link revoked.");
      if (selectedReqId) await loadWorkspace(selectedReqId);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitAdhocTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedReqId) return;
    try {
      await apiFetch(`/requests/${encodeURIComponent(selectedReqId)}/tasks`, {
        method: "POST",
        body: JSON.stringify({
          title: adhocForm.title,
          taskType: adhocForm.taskType,
          slaHours: Number(adhocForm.slaHours),
          targetQueueId: adhocForm.targetQueueId || undefined,
        }),
      });
      setShowAdhoc(false);
      setAdhocForm({ title: "", taskType: "ACTION", slaHours: 4, targetQueueId: "" });
      flash("ok", "Ad-hoc task added to workflow.");
      await loadWorkspace(selectedReqId);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openNotifications = async () => {
    setShowNotifs(true);
    try {
      const res = await apiFetch<{ items: any[]; unreadCount: number }>("/notifications");
      setNotifs(res.items);
      setNotifCount(res.unreadCount);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const markAllRead = async () => {
    await apiFetch("/notifications/read-all", { method: "POST" });
    setNotifCount(0);
    setNotifs((prev) => prev.map((n) => ({ ...n, isRead: true })));
  };

  const runAuditVerify = async () => {
    try {
      const res = await apiFetch<any>("/audit/integrity/verify", {
        method: "POST",
        body: JSON.stringify({ partitionMonth: verifyMonth }),
      });
      setVerifyResult(res);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const generateOneTimeLink = async () => {
    if (!workspace) return;
    try {
      const allowedDocs = getWorkspaceDocTypes(workspace).map((d) => d.documentType);
      const res = await apiFetch<any>(`/requests/${encodeURIComponent(workspace.request.id)}/upload-links`, {
        method: "POST",
        body: JSON.stringify({
          requestNumberLabel: workspace.request.requestNumber,
          allowedDocumentTypes: allowedDocs,
          maxFiles: 1,
          expiresInHours: 72,
          recipientHint: "client-ops",
        }),
      });
      setCreatedLinkUrl(res.uploadUrl);
      await loadWorkspace(workspace.request.id);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const uploadMoDocument = async () => {
    if (!workspace || !uploadFile) return;
    if (uploadFile.size === 0) {
      flash("err", "Cannot upload an empty (0-byte) file.");
      return;
    }
    try {
      const hash = await sha256Hex(uploadFile);
      const intent = await apiFetch<any>(`/requests/${encodeURIComponent(workspace.request.id)}/documents/upload-intent`, {
        method: "POST",
        body: JSON.stringify({
          documentType: uploadDocType,
          fileName: uploadFile.name,
          contentType: uploadFile.type || "",
          sizeBytes: uploadFile.size,
          sha256Hex: hash,
        }),
      });
      const safeUploadUrl = safeHttpUrl(intent.uploadUrl);
      if (!safeUploadUrl) throw new Error("Unsafe upload URL returned.");
      let uploadResp: Response;
      if (intent.uploadMethod === "POST" && intent.formFields) {
        const form = new FormData();
        for (const [k, v] of Object.entries(intent.formFields as Record<string, string>)) {
          form.append(k, v);
        }
        form.append("file", uploadFile);
        uploadResp = await fetch(safeUploadUrl, { method: "POST", body: form });
      } else {
        uploadResp = await fetch(safeUploadUrl, { method: "PUT", headers: intent.requiredHeaders, body: uploadFile });
      }
      if (!uploadResp.ok) throw new Error("MinIO upload failed");
      await apiFetch(`/documents/${encodeURIComponent(intent.documentId)}/complete`, { method: "POST" });
      setUploadFile(null);
      if (uploadInputRef.current) uploadInputRef.current.value = "";
      flash("ok", "Document uploaded — running AV scan.");
      setTimeout(() => void loadWorkspace(workspace.request.id), 1200);
    } catch (err: any) {
      flash("err", err.message);
      if (err?.code === "ERR_INVALID_FILE_TYPE" || err?.status === 415) {
        setUploadFile(null);
        if (uploadInputRef.current) uploadInputRef.current.value = "";
        void loadWorkspace(workspace.request.id);
      }
    }
  };

  const removeDoc = async (docId: string) => {
    if (!selectedReqId) return;
    try {
      await apiFetch(`/documents/${encodeURIComponent(docId)}`, { method: "DELETE" });
      flash("ok", "Document removed.");
      await loadWorkspace(selectedReqId);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const verifyDoc = async (docId: string, decision: "VERIFIED" | "REJECTED") => {
    try {
      const targetDoc = workspace?.documents?.find((d: any) => d.id === docId);
      const dtDef = workspace?.documentTypes?.find((dt: any) => dt.code === targetDoc?.documentType);
      const reqChecks: Array<{ checkKey: string }> =
        Array.isArray(dtDef?.verificationChecklist) && dtDef.verificationChecklist.length > 0
          ? dtDef.verificationChecklist
          : [{ checkKey: "ops_verified" }];
      const checklistResults = reqChecks.map((item) => ({
        checkKey: item.checkKey,
        passed: decision === "VERIFIED",
      }));
      await apiFetch(`/documents/${encodeURIComponent(docId)}/verify`, {
        method: "POST",
        body: JSON.stringify({
          decision,
          checklistResults,
          rejectionReason: decision === "REJECTED" ? "Signature or details mismatch" : undefined,
        }),
      });
      flash("ok", `Document marked ${decision} — signaled Temporal workflow.`);
      if (selectedReqId) await loadWorkspace(selectedReqId);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const addComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedReqId || !commentBody.trim()) return;
    try {
      await apiFetch(`/requests/${encodeURIComponent(selectedReqId)}/comments`, {
        method: "POST",
        body: JSON.stringify({ body: commentBody, visibility: commentVis }),
      });
      setCommentBody("");
      await loadWorkspace(selectedReqId);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  if (booting) return <div className="login-page" style={{ color: "#cbd5e1" }}>Loading SRT Platform…</div>;

  if (!session) {
    return (
      <div className="login-page">
        <div className="login-box">
          <div className="login-eyebrow"><ShieldCheck size={12} /> CIB &amp; Capital Markets Platform</div>
          <div className="row-between" style={{ alignItems: "flex-start" }}>
            <div>
              <h1 style={{ margin: 0, fontSize: 24, letterSpacing: "-0.025em" }}>Service Request Tracking</h1>
              <p className="muted" style={{ marginTop: 6, marginBottom: 0, maxWidth: 640 }}>
                Local OIDC dev login (swappable for Entra ID / Okta / Ping). Pick a persona to explore org-scoped queues,
                dynamic forms, Temporal workflows, one-time upload links, four-eyes SoD, and immutable audit trails.
              </p>
            </div>
            <button
              type="button"
              className="topbar-btn topbar-btn-icon"
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            >
              {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>
          <div className="persona-grid">
            {personas.map((p) => (
              <button key={p.persona_id} className="persona-card" onClick={() => void loginPersona(p.persona_id)}>
                <span className="avatar avatar-lg">{initialsOf(p.display_name)}</span>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 700, marginBottom: 3, fontSize: 13.5 }}>{p.display_name}</div>
                  <div className="muted" style={{ fontSize: 12, lineHeight: 1.4 }}>{p.description}</div>
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  const canInternal = session.permissions.includes("request:case:read_internal");
  const canAudit = session.permissions.includes("audit:log:read");
  const canReassign = session.permissions.includes("request:case:reassign_cross_team");
  const canVerify = session.permissions.includes("document:file:verify");
  const canCreateLink = session.permissions.includes("document:upload_link:create");
  const canUpdate = session.permissions.includes("request:case:update");
  const canLegalHold = session.permissions.includes("document:file:place_hold");
  const canAdhoc = session.permissions.includes("workflow:task:add_adhoc");
  const canAuthorCatalog = session.permissions.includes("catalog:config:author");
  const canManageRouting = session.permissions.includes("catalog:routing:manage");
  const canManageDocTypes = session.permissions.includes("document:type:manage");
  const canCatalogAdmin = canAuthorCatalog || canManageRouting || canManageDocTypes;
  const canDocumentAdmin = canManageDocTypes || canVerify || canLegalHold;
  const canOrgAdmin = session.permissions.includes("entitlement:org:manage");

  const criticalCount = requests.filter((r) => r.priority === "CRITICAL").length;
  const awaitingClientCount = requests.filter((r) => r.status === "AWAITING_CLIENT").length;
  const pingPongCount = requests.filter((r) => r.pingPongAlert).length;
  const filteredRequests = requests.filter((r) => {
    if (wbPriorityFilter === "ALL") return true;
    if (wbPriorityFilter === "PING_PONG") return Boolean(r.pingPongAlert);
    return r.priority === wbPriorityFilter;
  });

  return (
    <div className={`shell ${sidebarCollapsed ? "collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="brand-row">
          <div className="brand">
            <span className="brand-mark"><ShieldCheck size={17} /></span>
            <div className="brand-text">
              <span>SRT Operations</span>
              <span className="brand-sub">CIB · Temporal</span>
            </div>
          </div>
          <button
            type="button"
            className="collapse-btn"
            onClick={() => setSidebarCollapsed((c) => !c)}
            title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {sidebarCollapsed ? <PanelLeftOpen size={14} /> : <PanelLeftClose size={14} />}
          </button>
        </div>

        <div className="nav-section-label">Operations</div>
        <button className={`nav-btn ${nav === "workbench" ? "active" : ""}`} title="Queue Workbench" onClick={() => void goWorkbench(wbView, wbSearch, "push")}>
          <Inbox size={16} /> <span className="nav-label">Queue Workbench</span>
        </button>
        <button className={`nav-btn ${nav === "new" ? "active" : ""}`} title="New Service Request" onClick={() => void openIntake("push")}>
          <PlusCircle size={16} /> <span className="nav-label">New Service Request</span>
        </button>
        <button className={`nav-btn ${nav === "tasks" ? "active" : ""}`} title="Tasks & Four-Eyes" onClick={() => void loadTasks("queue_open", "push")}>
          <ClipboardList size={16} /> <span className="nav-label">Tasks &amp; Four-Eyes</span>
        </button>

        {(canAudit || canCatalogAdmin || canDocumentAdmin || canOrgAdmin) && (
          <div className="nav-section-label" style={{ marginTop: 8 }}>Administration</div>
        )}
        {canAudit && (
          <button className={`nav-btn ${nav === "audit" ? "active" : ""}`} title="Compliance Audit" onClick={() => void loadAudit("push")}>
            <FileCheck2 size={16} /> <span className="nav-label">Compliance Audit</span>
          </button>
        )}
        {canCatalogAdmin && (
          <button className={`nav-btn ${nav === "catalog" ? "active" : ""}`} title="Catalog Admin" onClick={() => openCatalogAdmin("push")}>
            <Settings2 size={16} /> <span className="nav-label">Catalog Admin</span>
          </button>
        )}
        {canDocumentAdmin && (
          <button className={`nav-btn ${nav === "documents" ? "active" : ""}`} title="Document Admin" onClick={() => openDocumentAdmin("push")}>
            <FileText size={16} /> <span className="nav-label">Document Admin</span>
          </button>
        )}
        {canOrgAdmin && (
          <button className={`nav-btn ${nav === "org" ? "active" : ""}`} title="Org & Access Admin" onClick={() => openOrgAdmin("push")}>
            <Users size={16} /> <span className="nav-label">Org &amp; Access Admin</span>
          </button>
        )}

        <div className="sidebar-footer">
          <div className="persona-row">
            <span className="avatar avatar-sm">{initialsOf(session.displayName)}</span>
            <div className="persona-meta">
              <div className="persona-name">{session.displayName}</div>
              <div className="persona-org">{session.orgUnit?.name}</div>
            </div>
          </div>
          <button className="nav-btn" title="Switch Persona / Sign Out" onClick={() => void logout()}>
            <LogOut size={15} /> <span className="logout-label">Sign Out</span>
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <h1 className="page-title">
            {nav === "workbench" && "Service Request Queue Workbench"}
            {nav === "new" && "Submit Service Request"}
            {nav === "tasks" && "Task Execution & Four-Eyes Approvals"}
            {nav === "audit" && "Immutable Hash-Chained Audit Log"}
            {nav === "catalog" && "Catalog, Form, Workflow & Routing Admin"}
            {nav === "documents" && "Document Governance, Types & File Formats"}
            {nav === "org" && "Organization, Teams, Queues, Roles & Delegations"}
            {nav === "detail" && workspace && `${workspace.request.requestNumber} — ${workspace.request.title}`}
          </h1>
          <div className="row">
            <button
              type="button"
              className="topbar-btn topbar-btn-icon"
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            >
              {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            </button>
            <button type="button" className="topbar-btn" onClick={() => void openNotifications()}>
              <Bell size={13} /> {notifCount} unread
            </button>
            <span className="badge">{session.queues.length} queues</span>
          </div>
        </header>

        <main className="content">
          {banner && (
            <div className={`banner banner-${banner.kind}`}>
              {banner.kind === "err" ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />}
              <span>{banner.msg}</span>
            </div>
          )}

          {nav === "workbench" && (
            <>
              <div className="kpi-grid">
                <button type="button" className={`kpi-card ${wbPriorityFilter === "ALL" ? "active" : ""}`} onClick={() => setWbPriorityFilter("ALL")}>
                  <div>
                    <div className="kpi-label">Visible Cases</div>
                    <div className="kpi-value">{requests.length}</div>
                    <div className="kpi-sub">Current queue scope</div>
                  </div>
                  <span className="kpi-icon kpi-icon-blue"><Inbox size={18} /></span>
                </button>
                <button type="button" className={`kpi-card ${wbPriorityFilter === "CRITICAL" ? "active" : ""}`} onClick={() => setWbPriorityFilter(wbPriorityFilter === "CRITICAL" ? "ALL" : "CRITICAL")}>
                  <div>
                    <div className="kpi-label">Critical Priority</div>
                    <div className="kpi-value">{criticalCount}</div>
                    <div className="kpi-sub">Immediate attention</div>
                  </div>
                  <span className="kpi-icon kpi-icon-red"><Flame size={18} /></span>
                </button>
                <button type="button" className={`kpi-card ${wbView === "awaiting_client" ? "active" : ""}`} onClick={() => void goWorkbench("awaiting_client", wbSearch, "push")}>
                  <div>
                    <div className="kpi-label">Awaiting Client</div>
                    <div className="kpi-value">{awaitingClientCount}</div>
                    <div className="kpi-sub">External intake pending</div>
                  </div>
                  <span className="kpi-icon kpi-icon-amber"><Clock size={18} /></span>
                </button>
                <button type="button" className={`kpi-card ${wbPriorityFilter === "PING_PONG" ? "active" : ""}`} onClick={() => setWbPriorityFilter(wbPriorityFilter === "PING_PONG" ? "ALL" : "PING_PONG")}>
                  <div>
                    <div className="kpi-label">Ping-Pong Alerts</div>
                    <div className="kpi-value">{pingPongCount}</div>
                    <div className="kpi-sub">Repeated reassignments</div>
                  </div>
                  <span className="kpi-icon kpi-icon-amber"><ArrowLeftRight size={18} /></span>
                </button>
              </div>

              <div className="card">
                <div className="toolbar-row">
                  <div className="tabs" style={{ marginBottom: 0 }}>
                    {[
                      ["my_queues", "My Queues"],
                      ["my_assigned", "Assigned To Me"],
                      ["team_unassigned", "Unassigned"],
                      ["awaiting_client", "Awaiting Client"],
                      ["awaiting_verification", "Awaiting Verification"],
                      ["pending_acceptance", "Pending Acceptance"],
                      ["submitted_by_me", "Submitted By Me"],
                    ].map(([k, lbl]) => (
                      <button key={k} className={`tab ${wbView === k ? "active" : ""}`} onClick={() => void goWorkbench(k, wbSearch, "push")}>{lbl}</button>
                    ))}
                  </div>
                  <form className="row" onSubmit={(e) => { e.preventDefault(); void goWorkbench(wbView, wbSearch, "push"); }}>
                    <div className="combobox-input-wrap">
                      <Search size={13} className="combobox-icon" />
                      <input className="input input-sm" style={{ paddingLeft: 28, width: 240 }} placeholder="Search case #, trade, account…" value={wbSearch} onChange={(e) => setWbSearch(e.target.value)} />
                    </div>
                    <button type="submit" className="btn btn-ghost btn-sm">Filter</button>
                  </form>
                </div>
                <div className="filter-pills" style={{ marginBottom: 12 }}>
                  {[
                    ["ALL", "All"],
                    ["CRITICAL", "Critical"],
                    ["HIGH", "High"],
                    ["MEDIUM", "Medium"],
                    ["LOW", "Low"],
                    ["PING_PONG", "Ping-Pong"],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      className={`pill-btn ${wbPriorityFilter === k ? "active" : ""}`}
                      onClick={() => setWbPriorityFilter(k)}
                    >
                      {lbl}
                    </button>
                  ))}
                  {wbPriorityFilter !== "ALL" && (
                    <span className="muted" style={{ fontSize: 11.5, marginLeft: 4 }}>
                      Showing {filteredRequests.length} of {requests.length}
                    </span>
                  )}
                </div>
                {selectedIds.length > 0 && canInternal && (
                  <div className="banner banner-info row-between">
                    <span><strong>{selectedIds.length}</strong> selected</span>
                    <div className="row">
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => void doBulkClaim()}>Bulk Claim</button>
                      {canReassign && (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={async () => {
                            const qres = await apiFetch<{ items: any[] }>("/admin/org/queues");
                            setWorkspace((w: any) => w ?? { queues: qres.items });
                            setReassignForm((f) => ({ ...f, targetQueueId: qres.items[0]?.id ?? "" }));
                            setBulkReassignMode(true);
                            setShowReassign(true);
                          }}
                        >
                          <ArrowLeftRight size={13} /> Bulk Reassign
                        </button>
                      )}
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSelectedIds([])}>Clear</button>
                    </div>
                  </div>
                )}
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th style={{ width: 32 }}>
                          <input
                            type="checkbox"
                            checked={filteredRequests.length > 0 && selectedIds.length === filteredRequests.length}
                            onChange={(e) => setSelectedIds(e.target.checked ? filteredRequests.map((r) => r.id) : [])}
                          />
                        </th>
                        <th>Case #</th><th>Type</th><th>Title</th><th>Account</th><th>Status</th><th>Priority</th>
                        <th>Queue</th><th>Trade / ISIN</th><th>SLA Due</th><th>Reassigns</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredRequests.length === 0 && (
                        <tr><td colSpan={11} className="muted center" style={{ padding: 28 }}>No requests match this view/filter. Create an SSI Update or Settlement Fail to get started.</td></tr>
                      )}
                      {filteredRequests.map((r) => (
                        <tr key={r.id} className="clickable" onClick={() => void loadWorkspace(r.id, "push")}>
                          <td onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={selectedIds.includes(r.id)}
                              onChange={(e) => setSelectedIds((prev) => e.target.checked ? [...prev, r.id] : prev.filter((id) => id !== r.id))}
                            />
                          </td>
                          <td className="mono">{r.requestNumber}</td>
                          <td><span className="badge">{r.requestTypeCode}</span></td>
                          <td><strong style={{ color: "var(--text)" }}>{r.title}</strong> {r.pingPongAlert && <span className="badge badge-err">Ping-Pong</span>}</td>
                          <td>
                            <div className="mono">{r.accountCode || "—"}</div>
                            {r.counterpartyId && <div className="muted" style={{ fontSize: 10.5 }}>{r.counterpartyId}</div>}
                          </td>
                          <td><span className={`badge ${r.status === "RESOLVED" ? "badge-ok" : r.status === "AWAITING_CLIENT" ? "badge-warn" : "badge-info"}`}>{r.status}</span></td>
                          <td><span className={`badge ${r.priority === "CRITICAL" ? "badge-err" : r.priority === "HIGH" ? "badge-warn" : ""}`}>{r.priority}</span></td>
                          <td className="mono">{r.ownerQueueCode}</td>
                          <td className="mono">{r.tradeId || r.isin || "—"}</td>
                          <td>{r.slaDueAt ? new Date(r.slaDueAt).toLocaleString() : "—"}</td>
                          <td>{r.reassignmentCount}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}

          {nav === "new" && !intakeBundle && (
            <div className="grid-cards">
              {requestTypes.map((rt) => (
                <div key={rt.code} className="card picker-card" onClick={() => void pickRequestType(rt.code, "push")}>
                  <div className="row-between" style={{ marginBottom: 6 }}>
                    <span className="badge badge-info">{rt.code}</span>
                    <span className="muted" style={{ fontSize: 11 }}>{rt.defaultSlaLabel}</span>
                  </div>
                  <h3 style={{ margin: "4px 0 6px", fontSize: 15 }}>{rt.title}</h3>
                  <p className="muted" style={{ margin: 0, fontSize: 12.5 }}>{rt.description}</p>
                </div>
              ))}
            </div>
          )}

          {nav === "new" && intakeBundle && (
            <form onSubmit={submitRequest}>
              <div className="card">
                <div className="row-between" style={{ marginBottom: 12 }}>
                  <span className="badge badge-info">{intakeBundle.requestType.code} · Schema Pinned at Submit</span>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => void openIntake("push")}>Change Request Type</button>
                </div>
                <div className="form-grid cols-3">
                  <div className="field">
                    <label className="field-label">Case Title <span className="req">*</span></label>
                    <input className="input" value={intakeTitle} onChange={(e) => setIntakeTitle(e.target.value)} required />
                  </div>
                  <div className="field">
                    <label className="field-label">Legal Entity <span className="req">*</span></label>
                    <select className="input" value={intakeLeId} onChange={(e) => setIntakeLeId(e.target.value)}>
                      {intakeBundle.defaultLegalEntities.map((le) => <option key={le.id} value={le.id}>{le.name}</option>)}
                    </select>
                  </div>
                  <div className="field">
                    <label className="field-label">Priority</label>
                    <select className="input" value={intakePriority} onChange={(e) => setIntakePriority(e.target.value)}>
                      {["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((p) => <option key={p} value={p}>{p}</option>)}
                    </select>
                  </div>
                </div>
              </div>
              <DynamicFormRenderer
                schema={intakeBundle.formSchema}
                values={intakeValues}
                onChange={setIntakeValues}
                fieldErrors={intakeErrors}
              />
              <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
                <button type="submit" className="btn btn-primary">Submit Service Request</button>
              </div>
            </form>
          )}

          {nav === "detail" && workspace && (
            <>
              <div className="card row-between">
                <div className="row" style={{ flexWrap: "wrap" }}>
                  <span className="badge badge-info">{workspace.request.status}</span>
                  <span className="badge">{workspace.request.priority}</span>
                  {workspace.request.accountCode && <span className="badge mono">{workspace.request.accountCode}</span>}
                  {workspace.request.counterpartyId && <span className="badge">{workspace.request.counterpartyId}</span>}
                  <span className="badge muted">v{workspace.request.rowVersion ?? 1}</span>
                  {workspace.request.acceptanceStatus === "PENDING_ACCEPTANCE" && (
                    <span className="badge badge-warn">Pending Queue Acceptance</span>
                  )}
                  {workspace.request.pingPongAlert && (
                    <span className="badge badge-err"><AlertTriangle size={12} /> Ping-Pong Escalated ({workspace.request.reassignmentCount}x)</span>
                  )}
                  {workspace.request.slaBreachedAt ? (
                    <span className="badge badge-err"><AlertTriangle size={12} /> SLA Breached</span>
                  ) : (workspace.request.slaWarningPct ?? 0) >= 75 ? (
                    <span className="badge badge-warn">SLA Warning {workspace.request.slaWarningPct}%</span>
                  ) : null}
                  <span className="muted" style={{ fontSize: 12 }}>Routed: {workspace.request.matchedRuleExplanation}</span>
                </div>
                <div className="row">
                  {canUpdate && !editing && (
                    <button className="btn btn-ghost btn-sm" onClick={() => { setEditTitle(workspace.request.title); setEditPriority(workspace.request.priority); setEditValues({ ...(workspace.request.payload ?? {}) }); setEditing(true); }}>
                      <Edit3 size={13} /> Edit Case
                    </button>
                  )}
                  {editing && (
                    <>
                      <button className="btn btn-primary btn-sm" onClick={() => void saveEdit()}>Save Changes</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button>
                    </>
                  )}
                  {canInternal && (
                    <button className="btn btn-ghost btn-sm" onClick={() => apiFetch(`/requests/${encodeURIComponent(workspace.request.id)}/claim`, { method: "POST" }).then(() => loadWorkspace(workspace.request.id)).catch((e) => flash("err", e.message))}>
                      Claim
                    </button>
                  )}
                  {workspace.request.acceptanceStatus === "PENDING_ACCEPTANCE" && canInternal && (
                    <button className="btn btn-primary btn-sm" onClick={() => apiFetch(`/requests/${encodeURIComponent(workspace.request.id)}/accept-handoff`, { method: "POST" }).then(() => loadWorkspace(workspace.request.id)).catch((e) => flash("err", e.message))}>
                      Accept Handoff
                    </button>
                  )}
                  {canReassign && (
                    <button className="btn btn-ghost btn-sm" onClick={() => { setBulkReassignMode(false); setReassignForm((f) => ({ ...f, targetQueueId: workspace.queues[0]?.id ?? "" })); setShowReassign(true); }}>
                      <ArrowLeftRight size={14} /> Reassign Team
                    </button>
                  )}
                </div>
              </div>

              <div className="split">
                <div>
                  {editing && (
                    <div className="card">
                      <div className="form-grid cols-2">
                        <div className="field">
                          <label className="field-label">Case Title</label>
                          <input className="input" value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
                        </div>
                        <div className="field">
                          <label className="field-label">Priority</label>
                          <select className="input" value={editPriority} onChange={(e) => setEditPriority(e.target.value)}>
                            {["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((p) => <option key={p} value={p}>{p}</option>)}
                          </select>
                        </div>
                      </div>
                    </div>
                  )}
                  {workspace.pinnedFormSchema && (
                    <DynamicFormRenderer
                      schema={workspace.pinnedFormSchema}
                      values={editing ? editValues : workspace.request.payload}
                      onChange={editing ? setEditValues : () => {}}
                      readOnly={!editing}
                      maskedFields={workspace.request.maskedFields ?? []}
                    />
                  )}

                  <div className="card">
                    <div className="row-between" style={{ marginBottom: 10 }}>
                      <h4 className="section-title" style={{ margin: 0 }}>Client &amp; Supporting Documents</h4>
                      {canCreateLink && (
                        <button className="btn btn-ghost btn-sm" onClick={() => void generateOneTimeLink()}>
                          <Link2 size={14} /> Generate One-Time Client Link
                        </button>
                      )}
                    </div>
                    {createdLinkUrl && safeHttpUrl(createdLinkUrl) && (
                      <div className="banner banner-info">
                        <strong>One-time link (copied/shown once):</strong>{" "}
                        <a href={safeHttpUrl(createdLinkUrl)!} target="_blank" rel="noopener noreferrer" className="mono">{createdLinkUrl}</a>
                      </div>
                    )}
                    <div className="row" style={{ marginBottom: 12 }}>
                      <select className="input" style={{ maxWidth: 280 }} value={uploadDocType} onChange={(e) => setUploadDocType(e.target.value)}>
                        {getWorkspaceDocTypes(workspace).map((d) => (
                          <option key={d.documentType} value={d.documentType}>
                            {d.label && d.label !== d.documentType ? `${d.documentType} — ${d.label}` : d.documentType}
                          </option>
                        ))}
                      </select>
                      <input
                        ref={uploadInputRef}
                        type="file"
                        accept={(() => {
                          const activeDt = (workspace.documentTypes ?? []).find((x: any) => x.code === uploadDocType);
                          return buildAcceptAttr(activeDt?.allowedMimeTypes, workspace.fileFormats ?? []);
                        })()}
                        onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                      />
                      <button className="btn btn-primary btn-sm" disabled={!uploadFile} onClick={() => void uploadMoDocument()}>
                        <Upload size={14} /> MO Upload
                      </button>
                    </div>
                    {(() => {
                      const activeDt = (workspace.documentTypes ?? []).find((x: any) => x.code === uploadDocType);
                      if (!activeDt) return null;
                      const mimes = formatMimeLabels(activeDt.allowedMimeTypes ?? [], workspace.fileFormats ?? []);
                      return (
                        <div className="muted" style={{ fontSize: 11, marginTop: -6, marginBottom: 10 }}>
                          Allowed for <span className="mono">{activeDt.code}</span>: {mimes || "Any"} · Max {Math.round((activeDt.maxSizeBytes ?? 0) / (1024 * 1024))} MB
                        </div>
                      );
                    })()}
                    {workspace.documents.map((d: any) => {
                      const isInvalidType = d.scanStatus === "INVALID_FILE_TYPE" || d.quarantineReason === "MIME_MISMATCH";
                      return (
                      <div key={d.id} className="task-item row-between">
                        <div>
                          <div>
                            <strong>{d.fileName}</strong> <span className="badge">{d.documentType}</span>{" "}
                            <span className="badge">{d.sourceChannel}</span>{" "}
                            {isInvalidType ? (
                              <span className="badge badge-err" title={d.rejectionReason || undefined}>
                                Invalid File Type
                              </span>
                            ) : (
                              <span className={`badge ${d.scanStatus === "CLEAN" ? "badge-ok" : d.scanStatus === "QUARANTINED" ? "badge-err" : "badge-warn"}`}>
                                AV: {d.scanStatus}{d.quarantineReason ? ` · ${d.quarantineReason}` : ""}
                              </span>
                            )}{" "}
                            <span className={`badge ${d.verificationStatus === "VERIFIED" ? "badge-ok" : d.verificationStatus === "REJECTED" ? "badge-err" : ""}`}>{d.verificationStatus}</span>{" "}
                            {d.legalHold && <span className="badge badge-err"><Lock size={11} /> Legal Hold</span>}
                          </div>
                          {isInvalidType && d.rejectionReason && (
                            <div className="muted" style={{ fontSize: 11.5, color: "#b91c1c", marginTop: 4 }}>{d.rejectionReason}</div>
                          )}
                        </div>
                        <div className="row">
                          {d.scanStatus === "CLEAN" && (
                            <button className="btn btn-ghost btn-sm" onClick={() => void downloadDoc(d.id)}>
                              <Download size={13} /> Download
                            </button>
                          )}
                          {(isInvalidType || d.scanStatus === "QUARANTINED" || d.scanStatus === "SCAN_FAILED" || d.verificationStatus === "REJECTED") && (
                            <button
                              className="btn btn-ghost btn-sm"
                              onClick={() => {
                                setUploadDocType(d.documentType);
                                uploadInputRef.current?.click();
                              }}
                            >
                              <Upload size={13} /> Replace
                            </button>
                          )}
                          {canLegalHold && (
                            <button className="btn btn-ghost btn-sm" onClick={() => void toggleLegalHold(d.id, !d.legalHold)}>
                              <Lock size={13} /> {d.legalHold ? "Release Hold" : "Legal Hold"}
                            </button>
                          )}
                          {!d.legalHold && d.verificationStatus !== "VERIFIED" && (
                            <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void removeDoc(d.id)}>
                              <Trash2 size={13} /> Remove
                            </button>
                          )}
                          {canVerify && d.scanStatus === "CLEAN" && d.verificationStatus === "PENDING" && (
                            <>
                              <button className="btn btn-primary btn-sm" onClick={() => void verifyDoc(d.id, "VERIFIED")}>Verify</button>
                              <button className="btn btn-danger btn-sm" onClick={() => void verifyDoc(d.id, "REJECTED")}>Reject</button>
                            </>
                          )}
                        </div>
                      </div>
                      );
                    })}
                    {workspace.documents.length === 0 && <div className="muted">No documents attached yet.</div>}
                    {(workspace.uploadLinks ?? []).length > 0 && (
                      <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px solid #edf1f6" }}>
                        <div className="muted" style={{ fontSize: 11.5, fontWeight: 600, marginBottom: 6 }}>Issued Client Upload Links</div>
                        {workspace.uploadLinks.map((lnk: any) => (
                          <div key={lnk.linkId} className="row-between" style={{ fontSize: 12, padding: "4px 0" }}>
                            <div>
                              <span className="mono">{lnk.allowedDocumentTypes.join(", ")}</span>{" "}
                              <span className={`badge ${lnk.revoked ? "badge-err" : lnk.consumed ? "badge-ok" : "badge-info"}`}>
                                {lnk.revoked ? "Revoked" : lnk.consumed ? "Used" : `Active (${lnk.usedCount}/${lnk.maxFiles})`}
                              </span>
                            </div>
                            {!lnk.revoked && !lnk.consumed && canCreateLink && (
                              <button className="btn btn-ghost btn-sm" onClick={() => void revokeUploadLink(lnk.linkId)}>Revoke</button>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                <div>
                  <div className="card">
                    <div className="row-between" style={{ marginBottom: 8 }}>
                      <h4 className="section-title" style={{ margin: 0 }}>Temporal Workflow Tasks ({workspace.workflow?.status ?? "INITIALIZING"})</h4>
                      {canAdhoc && (workspace.workflow?.tasks ?? []).length > 0 && (
                        <button className="btn btn-ghost btn-sm" onClick={() => setShowAdhoc(true)}>
                          <Plus size={13} /> Add Task
                        </button>
                      )}
                    </div>
                    {(workspace.workflow?.tasks ?? []).length === 0 && (
                      <div className="muted">Workflow tasks initializing via Temporal…</div>
                    )}
                    {(workspace.workflow?.tasks ?? []).map((t: any) => (
                      <div key={t.id} className="task-item">
                        <div className="row-between">
                          <strong style={{ fontSize: 12.5 }}>{t.taskCode}: {t.title}</strong>
                          <span className={`badge ${t.status === "COMPLETED" ? "badge-ok" : t.status === "READY" ? "badge-info" : t.status === "WAITING_EXTERNAL" ? "badge-warn" : ""}`}>{t.status}</span>
                        </div>
                        <div className="muted" style={{ fontSize: 11, margin: "4px 0 6px" }}>{t.taskType} · Attempt {t.attemptNumber}</div>
                        <div className="row">
                          {["READY", "IN_PROGRESS", "WAITING_EXTERNAL"].includes(t.status) && t.taskType !== "FOUR_EYES_APPROVAL" && canInternal && (
                            <button className="btn btn-primary btn-sm" onClick={() => void doTaskAction(t.id, "complete")}>Complete Task</button>
                          )}
                          {["READY", "IN_PROGRESS"].includes(t.status) && t.taskType === "FOUR_EYES_APPROVAL" && (
                            <>
                              <button className="btn btn-primary btn-sm" onClick={() => void doTaskAction(t.id, "approve", { note: "Four-eyes approved" })}>Approve (Checker)</button>
                              <button className="btn btn-danger btn-sm" onClick={() => void doTaskAction(t.id, "reject", { reasonCode: "POLICY_REJECT", note: "Rejected — rework required" })}>Reject</button>
                            </>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="card">
                    <h4 className="section-title">Comments &amp; Handoff Notes</h4>
                    {workspace.comments.map((c: any) => (
                      <div key={c.id} style={{ borderBottom: "1px solid #edf1f6", padding: "6px 0" }}>
                        <div className="row-between" style={{ fontSize: 11.5 }}>
                          <strong>{c.authorName}</strong>
                          <span className={`badge ${c.visibility === "INTERNAL_OPS" ? "badge-warn" : ""}`}>{c.visibility}</span>
                        </div>
                        <div style={{ marginTop: 2 }}>{c.body}</div>
                      </div>
                    ))}
                    <form onSubmit={addComment} style={{ marginTop: 10 }}>
                      <textarea className="input" rows={2} placeholder="Add note…" value={commentBody} onChange={(e) => setCommentBody(e.target.value)} />
                      <div className="row-between" style={{ marginTop: 6 }}>
                        <select className="input" style={{ maxWidth: 160 }} value={commentVis} onChange={(e) => setCommentVis(e.target.value as any)}>
                          <option value="PUBLIC">Public (FO Visible)</option>
                          {canInternal && <option value="INTERNAL_OPS">Internal Ops Only</option>}
                        </select>
                        <button type="submit" className="btn btn-ghost btn-sm">Post Comment</button>
                      </div>
                    </form>
                  </div>

                  <div className="card">
                    <h4 className="section-title">Reassignment History</h4>
                    {workspace.reassignmentHistory.map((h: any) => (
                      <div key={h.id} style={{ fontSize: 12, padding: "5px 0", borderBottom: "1px solid #edf1f6" }}>
                        <strong>{h.eventKind}</strong> · <span className="badge">{h.reasonCode}</span>
                        <div className="muted">{h.handoffNote || "—"}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </>
          )}

          {nav === "tasks" && (
            <div className="card">
              <div className="tabs">
                {[["queue_open", "Queue Open"], ["assigned", "My Assigned"], ["awaiting_approval", "Four-Eyes Checker Queue"], ["blocked", "Waiting Client / Blocked"]].map(([k, lbl]) => (
                  <button key={k} className={`tab ${taskTab === k ? "active" : ""}`} onClick={() => void loadTasks(k, "push")}>{lbl}</button>
                ))}
              </div>
              <table className="data-table">
                <thead><tr><th>Task #</th><th>Code</th><th>Title</th><th>Type</th><th>Status</th><th>Action</th></tr></thead>
                <tbody>
                  {myTasks.map((t) => (
                    <tr key={t.id}>
                      <td className="mono">{t.taskNumber}</td>
                      <td className="mono">{t.taskCode}</td>
                      <td>{t.title}</td>
                      <td><span className="badge">{t.taskType}</span></td>
                      <td><span className="badge badge-info">{t.status}</span></td>
                      <td><button className="btn btn-ghost btn-sm" onClick={() => void loadWorkspace(t.requestId, "push")}>Open Case</button></td>
                    </tr>
                  ))}
                  {myTasks.length === 0 && <tr><td colSpan={6} className="muted center" style={{ padding: 20 }}>No tasks in this tab.</td></tr>}
                </tbody>
              </table>
            </div>
          )}

          {nav === "catalog" && canCatalogAdmin && (
            <CatalogAdminPage canAuthor={canAuthorCatalog} canManageRouting={canManageRouting} canManageDocTypes={canManageDocTypes} flash={flash} theme={theme} />
          )}

          {nav === "documents" && canDocumentAdmin && (
            <DocumentAdminPage flash={flash} theme={theme} syncUrl={true} />
          )}

          {nav === "org" && canOrgAdmin && (
            <OrgAdminPage flash={flash} theme={theme} />
          )}

          {nav === "audit" && (
            <div className="card">
              <div className="row-between" style={{ marginBottom: 10 }}>
                <h4 className="section-title" style={{ margin: 0 }}>Hash-Chained Audit Trail ({auditEvents.length})</h4>
                <div className="row">
                  <input className="input input-sm" type="month" value={verifyMonth} onChange={(e) => setVerifyMonth(e.target.value)} />
                  <button className="btn btn-primary btn-sm" onClick={() => void runAuditVerify()}>
                    <ShieldCheck size={14} /> Verify Chain Integrity
                  </button>
                </div>
              </div>
              {verifyResult && (
                <div className={`banner ${verifyResult.valid ? "banner-ok" : "banner-err"}`}>
                  {verifyResult.valid ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
                  <span>
                    {verifyResult.partitionMonth}: {verifyResult.valid ? "VALID" : "TAMPER DETECTED"} ({verifyResult.checkedEntries} entries checked)
                  </span>
                </div>
              )}
              <table className="data-table">
                <thead><tr><th>Seq</th><th>Event</th><th>Service</th><th>Outcome</th><th>Resource</th><th>Chain Hash (prefix)</th><th>Time</th></tr></thead>
                <tbody>
                  {auditEvents.map((a) => (
                    <tr key={a.id}>
                      <td className="mono">{a.sequenceNo}</td>
                      <td className="mono">{a.eventType}</td>
                      <td>{a.sourceService}</td>
                      <td><span className={`badge ${a.outcome === "DENY" ? "badge-err" : "badge-ok"}`}>{a.outcome}</span></td>
                      <td className="mono">{a.resourceType}/{a.resourceId?.slice(0, 8)}</td>
                      <td className="mono">{a.entryHash?.slice(0, 14)}…</td>
                      <td>{new Date(a.occurredAt).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </main>
      </div>

      {showReassign && workspace && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>
              {bulkReassignMode ? `Bulk Reassign ${selectedIds.length} Requests` : "Reassign Request to Another Team / Queue"}
            </h3>
            <form onSubmit={doReassign}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Target Queue</label>
                <select className="input" value={reassignForm.targetQueueId} onChange={(e) => setReassignForm({ ...reassignForm, targetQueueId: e.target.value })}>
                  {workspace.queues.map((q: any) => (
                    <option key={q.id} value={q.id}>{q.code} — {q.name} ({q.acceptanceMode})</option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Reason Code</label>
                <select className="input" value={reassignForm.reasonCode} onChange={(e) => setReassignForm({ ...reassignForm, reasonCode: e.target.value })}>
                  {reassignReasons.map((rc) => (
                    <option key={rc.value} value={rc.value}>{rc.label} ({rc.value})</option>
                  ))}
                  {reassignReasons.length === 0 && <option value="">Loading reason codes…</option>}
                </select>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Task Cascade Policy</label>
                <select className="input" value={reassignForm.taskCascadePolicy} onChange={(e) => setReassignForm({ ...reassignForm, taskCascadePolicy: e.target.value })}>
                  <option value="REASSIGN_OPEN_TASKS">Reassign request + open tasks</option>
                  <option value="REASSIGN_REQUEST_ONLY">Reassign request only (keep specialist tasks)</option>
                </select>
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label className="field-label">Handoff Note (min 15 chars)</label>
                <textarea className="input" rows={3} minLength={15} required value={reassignForm.handoffNote} onChange={(e) => setReassignForm({ ...reassignForm, handoffNote: e.target.value })} placeholder="Explain root cause or why this belongs to the target queue…" />
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => { setShowReassign(false); setBulkReassignMode(false); }}>Cancel</button>
                <button type="submit" className="btn btn-primary">Confirm Reassignment</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showAdhoc && workspace && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>Add Ad-Hoc Workflow Task</h3>
            <form onSubmit={submitAdhocTask}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Task Title <span className="req">*</span></label>
                <input className="input" required minLength={3} value={adhocForm.title} onChange={(e) => setAdhocForm({ ...adhocForm, title: e.target.value })} placeholder="e.g., Legal review of non-standard indemnity clause" />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Task Type</label>
                  <select className="input" value={adhocForm.taskType} onChange={(e) => setAdhocForm({ ...adhocForm, taskType: e.target.value })}>
                    {["ACTION", "DOC_VERIFICATION", "FOUR_EYES_APPROVAL", "EXTERNAL_SYSTEM_UPDATE", "RECONCILIATION"].map((tt) => (
                      <option key={tt} value={tt}>{tt}</option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">SLA (hours)</label>
                  <input className="input" type="number" min={1} max={168} value={adhocForm.slaHours} onChange={(e) => setAdhocForm({ ...adhocForm, slaHours: Number(e.target.value) })} />
                </div>
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label className="field-label">Target Queue (optional)</label>
                <select className="input" value={adhocForm.targetQueueId} onChange={(e) => setAdhocForm({ ...adhocForm, targetQueueId: e.target.value })}>
                  <option value="">Same queue as case</option>
                  {workspace.queues.map((q: any) => <option key={q.id} value={q.id}>{q.code} — {q.name}</option>)}
                </select>
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowAdhoc(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Add Task</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {conflictDiff && (
        <div className="modal-backdrop">
          <div className="modal" style={{ maxWidth: 660 }}>
            <h3 style={{ marginTop: 0, color: "#b91c1c" }}>Edit Conflict (412 Precondition Failed)</h3>
            <p className="muted" style={{ fontSize: 12.5 }}>
              Another user updated this request (now v{conflictDiff.latest.request.rowVersion}). Compare changes before reloading:
            </p>
            <table className="mini-table" style={{ marginBottom: 14 }}>
              <thead><tr><th>Field</th><th>Your Edit</th><th>Latest Server Value</th></tr></thead>
              <tbody>
                {conflictDiff.rows.map((r) => (
                  <tr key={r.field}>
                    <td className="mono">{r.field}</td>
                    <td className="mono">{r.yours}</td>
                    <td className="mono">{r.server}</td>
                  </tr>
                ))}
                {conflictDiff.rows.length === 0 && (
                  <tr><td colSpan={3} className="muted center">No field-level differences detected.</td></tr>
                )}
              </tbody>
            </table>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-ghost" onClick={() => setConflictDiff(null)}>Keep Reviewing</button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  const latest = conflictDiff.latest;
                  setWorkspace(latest);
                  setEditTitle(latest.request.title);
                  setEditPriority(latest.request.priority);
                  setEditValues({ ...(latest.request.payload ?? {}) });
                  setConflictDiff(null);
                  setEditing(false);
                }}
              >
                Reload Latest
              </button>
            </div>
          </div>
        </div>
      )}

      {showNotifs && (
        <div className="modal-backdrop">
          <div className="modal">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <h3 style={{ margin: 0 }}>Notifications ({notifCount} unread)</h3>
              <div className="row">
                <button className="btn btn-ghost btn-sm" onClick={() => void markAllRead()}>Mark All Read</button>
                <button className="btn btn-ghost btn-sm" onClick={() => setShowNotifs(false)}>Close</button>
              </div>
            </div>
            <div style={{ maxHeight: 360, overflowY: "auto" }}>
              {notifs.length === 0 && <div className="muted center" style={{ padding: 16 }}>No notifications yet.</div>}
              {notifs.map((n) => (
                <div key={n.id} className="task-item">
                  <div className="row-between">
                    <strong style={{ fontSize: 12.5 }}>{n.title}</strong>
                    <span className={`badge ${n.severity === "CRITICAL" ? "badge-err" : n.severity === "WARNING" ? "badge-warn" : "badge-info"}`}>{n.severity}</span>
                  </div>
                  <div className="muted" style={{ fontSize: 12 }}>{n.body}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
