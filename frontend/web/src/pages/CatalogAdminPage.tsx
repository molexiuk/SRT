import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CalendarClock,
  CheckCircle2,
  Code2,
  Copy,
  Edit3,
  Eye,
  FileText,
  GitBranch,
  Layers,
  Play,
  Plus,
  Route,
  Save,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { apiFetch } from "../api/client";
import { FormBuilderStudio } from "../components/catalog-admin/FormBuilderStudio";
import { WorkflowBuilderStudio } from "../components/catalog-admin/WorkflowBuilderStudio";
import { DynamicFormRenderer } from "../components/dynamic-form/DynamicFormRenderer";
import { FormSchema } from "../components/dynamic-form/astEval";
import { FileFormatPolicy, formatMimeLabels } from "../utils/fileTypes";

type AdminTab = "types" | "forms" | "workflows" | "routing" | "docs" | "calendars";

interface Props {
  canAuthor: boolean;
  canManageRouting: boolean;
  canManageDocTypes?: boolean;
  flash: (kind: "ok" | "err" | "warn", msg: string) => void;
}

const AST_OPS = ["eq", "neq", "in", "notIn", "gt", "gte", "lt", "lte", "isEmpty", "notEmpty", "matches"];
const PRIORITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"] as const;

function parseRuleValue(op: string, raw: string): unknown {
  if (op === "isEmpty" || op === "notEmpty") return undefined;
  if (op === "in" || op === "notIn") {
    return raw.split(",").map((s) => s.trim()).filter(Boolean).map((s) => (s === "true" ? true : s === "false" ? false : s));
  }
  const t = raw.trim();
  if (t === "true") return true;
  if (t === "false") return false;
  if (t !== "" && !Number.isNaN(Number(t)) && ["gt", "gte", "lt", "lte"].includes(op)) return Number(t);
  return t;
}

function formatRuleValue(val: unknown): string {
  if (val === undefined || val === null) return "";
  if (Array.isArray(val)) return val.join(", ");
  return String(val);
}

function computeDagLevels(tasks: any[], edges: { from: string; to: string }[]): { levels: any[][]; hasCycle: boolean } {
  const codes = new Set(tasks.map((t) => t.taskCode));
  const byCode = new Map(tasks.map((t) => [t.taskCode, t]));
  const indeg = new Map<string, number>();
  const adj = new Map<string, string[]>();
  for (const c of codes) {
    indeg.set(c, 0);
    adj.set(c, []);
  }
  for (const e of edges) {
    if (!codes.has(e.from) || !codes.has(e.to) || e.from === e.to) continue;
    adj.get(e.from)!.push(e.to);
    indeg.set(e.to, (indeg.get(e.to) ?? 0) + 1);
  }
  const levels: any[][] = [];
  let frontier = [...indeg.entries()].filter(([, d]) => d === 0).map(([c]) => c);
  let visited = 0;
  while (frontier.length > 0) {
    levels.push(frontier.map((c) => byCode.get(c)).filter(Boolean));
    const next: string[] = [];
    for (const u of frontier) {
      visited += 1;
      for (const v of adj.get(u) ?? []) {
        const nd = (indeg.get(v) ?? 1) - 1;
        indeg.set(v, nd);
        if (nd === 0) next.push(v);
      }
    }
    frontier = next;
  }
  return { levels, hasCycle: visited < codes.size };
}

function buildCatalogUrl(tab: AdminTab, typeCode?: string, versionId?: string): string {
  const qs = new URLSearchParams();
  if (tab && tab !== "types") qs.set("tab", tab);
  if (typeCode && tab !== "types" && tab !== "docs" && tab !== "calendars") qs.set("type", typeCode);
  if (versionId && (tab === "forms" || tab === "workflows")) qs.set("v", versionId);
  const s = qs.toString();
  return s ? `/admin/catalog?${s}` : "/admin/catalog";
}

function readCatalogUrl(): { tab: AdminTab; typeCode: string; versionId: string } {
  const qs = new URLSearchParams(window.location.search);
  const rawTab = qs.get("tab") ?? "types";
  const validTabs: AdminTab[] = ["types", "forms", "workflows", "routing", "docs", "calendars"];
  return {
    tab: validTabs.includes(rawTab as AdminTab) ? (rawTab as AdminTab) : "types",
    typeCode: qs.get("type") ?? "",
    versionId: qs.get("v") ?? "",
  };
}

export function CatalogAdminPage({ canAuthor, canManageRouting, canManageDocTypes = false, flash }: Props) {
  const initUrl = useMemo(() => readCatalogUrl(), []);
  const pendingVerRef = useRef<string>(initUrl.versionId);
  const [tab, setTab] = useState<AdminTab>(initUrl.tab);
  const [requestTypes, setRequestTypes] = useState<any[]>([]);
  const [queues, setQueues] = useState<any[]>([]);
  const [slaPolicies, setSlaPolicies] = useState<any[]>([]);
  const [documentTypes, setDocumentTypes] = useState<any[]>([]);
  const [fileFormats, setFileFormats] = useState<FileFormatPolicy[]>([]);
  const [legalEntities, setLegalEntities] = useState<{ value: string; label: string }[]>([]);
  const [sensitivityTiers, setSensitivityTiers] = useState<{ value: string; label: string }[]>([]);
  const [calendars, setCalendars] = useState<any[]>([]);
  const [selectedCalCode, setSelectedCalCode] = useState<string>("");
  const [reasonCodes, setReasonCodes] = useState<any[]>([]);
  const [showCalModal, setShowCalModal] = useState(false);
  const [calForm, setCalForm] = useState({ code: "", name: "", timezone: "UTC", openHour: 8, closeHour: 18, workDays: [1, 2, 3, 4, 5] });
  const [holidayForm, setHolidayForm] = useState({ holidayDate: "", label: "" });
  const [showReasonModal, setShowReasonModal] = useState(false);
  const [editingReasonCode, setEditingReasonCode] = useState<string | null>(null);
  const [reasonForm, setReasonForm] = useState({ code: "", label: "", description: "", sortOrder: 100, active: true });
  const [selectedTypeCode, setSelectedTypeCode] = useState<string>(initUrl.typeCode);

  const syncUrl = useCallback((nextTab: AdminTab, nextType?: string, nextVerId?: string, mode: "push" | "replace" = "push") => {
    const url = buildCatalogUrl(nextTab, nextType, nextVerId);
    if (`${window.location.pathname}${window.location.search}` === url) return;
    if (mode === "replace") window.history.replaceState({}, "", url);
    else window.history.pushState({}, "", url);
  }, []);

  useEffect(() => {
    const onPop = () => {
      if (!window.location.pathname.startsWith("/admin/catalog")) return;
      const u = readCatalogUrl();
      pendingVerRef.current = u.versionId;
      setTab(u.tab);
      if (u.typeCode) setSelectedTypeCode(u.typeCode);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  // Request type modal
  const [showTypeModal, setShowTypeModal] = useState(false);
  const [editingTypeCode, setEditingTypeCode] = useState<string | null>(null);
  const [typeForm, setTypeForm] = useState({
    code: "",
    title: "",
    description: "",
    assetClass: "FIXED_INCOME",
    defaultSensitivityTier: "PUBLIC_INTERNAL",
    defaultSlaLabel: "8 hrs (4 hrs Critical)",
    initialQueueId: "",
    initialSlaPolicyId: "",
    bootstrapStarter: true,
    active: true,
  });

  // Form Schema Builder state
  const [formVersions, setFormVersions] = useState<any[]>([]);
  const [selectedFormVerId, setSelectedFormVerId] = useState<string>("");
  const [formDoc, setFormDoc] = useState<any | null>(null);
  const [formChangeSummary, setFormChangeSummary] = useState("");
  const [formMode, setFormMode] = useState<"visual" | "preview" | "json">("visual");
  const [formJsonText, setFormJsonText] = useState("");
  const [previewValues, setPreviewValues] = useState<Record<string, any>>({});

  // Workflow DAG Builder state
  const [wfVersions, setWfVersions] = useState<any[]>([]);
  const [selectedWfVerId, setSelectedWfVerId] = useState<string>("");
  const [wfDoc, setWfDoc] = useState<any | null>(null);
  const [wfChangeSummary, setWfChangeSummary] = useState("");
  const [wfMode, setWfMode] = useState<"visual" | "json">("visual");
  const [wfJsonText, setWfJsonText] = useState("");
  const [activeFormSchemaForWf, setActiveFormSchemaForWf] = useState<FormSchema | null>(null);

  // Routing & SLA state
  const [rules, setRules] = useState<any[]>([]);
  const [simLeId, setSimLeId] = useState("");
  const [simPriority, setSimPriority] = useState("HIGH");
  const [simPayloadText, setSimPayloadText] = useState('{\n  "settlement_venue": "DTCC",\n  "currency": "USD"\n}');
  const [simResult, setSimResult] = useState<any | null>(null);

  const [showSlaModal, setShowSlaModal] = useState(false);
  const [editingSlaId, setEditingSlaId] = useState<string | null>(null);
  const [slaForm, setSlaForm] = useState<any>({
    code: "",
    businessCalendarCode: "TARGET2",
    priorityTargets: {
      LOW: { slaHours: 24, olaHours: 8 },
      MEDIUM: { slaHours: 12, olaHours: 6 },
      HIGH: { slaHours: 8, olaHours: 4 },
      CRITICAL: { slaHours: 4, olaHours: 2 },
    },
  });

  // Document Types modal (owned by document-service)
  const [showDocModal, setShowDocModal] = useState(false);
  const [editingDocCode, setEditingDocCode] = useState<string | null>(null);
  const [docForm, setDocForm] = useState<any>({
    code: "",
    label: "",
    description: "",
    category: "GENERAL",
    allowedMimeTypes: ["application/pdf", "image/png", "image/jpeg"],
    maxSizeMb: 20,
    defaultRetentionDays: 2555,
    defaultSensitivityTier: "CONFIDENTIAL",
    verificationChecklist: [] as { checkKey: string; label: string }[],
    active: true,
  });
  const [showFmtModal, setShowFmtModal] = useState(false);
  const [fmtForm, setFmtForm] = useState({
    mimeType: "",
    label: "",
    category: "OFFICE",
    extensions: "",
    validatorKind: "TEXT",
    maxSizeMb: 50,
  });

  const selectedType = useMemo(
    () => requestTypes.find((r) => r.code === selectedTypeCode) ?? null,
    [requestTypes, selectedTypeCode]
  );

  const loadBase = useCallback(async () => {
    const [rtRes, qRes, slaRes, leRes, dtRes, fmtRes, sensRes, calRes, rcRes] = await Promise.all([
      apiFetch<{ items: any[] }>("/admin/catalog/request-types?activeOnly=false"),
      apiFetch<{ items: any[] }>("/admin/org/queues"),
      apiFetch<{ items: any[] }>("/admin/catalog/sla-policies"),
      apiFetch<{ items: any[] }>("/catalog/lookups/legal_entities"),
      apiFetch<{ items: any[] }>("/document-types?activeOnly=false"),
      apiFetch<{ items: FileFormatPolicy[] }>("/file-formats?enabledOnly=false"),
      apiFetch<{ items: { value: string; label: string }[] }>("/catalog/lookups/sensitivity_tiers?limit=50").catch(() => ({ items: [] })),
      apiFetch<{ items: any[] }>("/admin/catalog/business-calendars?includeInactive=true").catch(() => ({ items: [] })),
      apiFetch<{ items: any[] }>("/admin/requests/reassignment-reason-codes?includeInactive=true").catch(() => ({ items: [] })),
    ]);
    setRequestTypes(rtRes.items);
    setQueues(qRes.items);
    setSlaPolicies(slaRes.items);
    setLegalEntities(leRes.items);
    setDocumentTypes(dtRes.items);
    setFileFormats(fmtRes.items);
    setSensitivityTiers(sensRes.items ?? []);
    setCalendars(calRes.items ?? []);
    setReasonCodes(rcRes.items ?? []);
    setSelectedCalCode((prev) => prev || calRes.items?.[0]?.code || "");
    if (!selectedTypeCode && rtRes.items[0]?.code) setSelectedTypeCode(rtRes.items[0].code);
    if (!simLeId && leRes.items[0]?.value) setSimLeId(leRes.items[0].value);
  }, [selectedTypeCode, simLeId]);

  useEffect(() => {
    void loadBase().catch((e: any) => flash("err", e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const loadFormVersions = useCallback(async (code: string, pickId?: string) => {
    if (!code) return;
    const res = await apiFetch<{ items: any[] }>(`/admin/catalog/form-schemas?requestTypeCode=${encodeURIComponent(code)}`);
    setFormVersions(res.items);
    const chosen = res.items.find((x) => x.id === pickId) ?? res.items[0] ?? null;
    setSelectedFormVerId(chosen?.id ?? "");
    setFormDoc(chosen ? structuredClone(chosen.schemaDocument) : null);
    setFormJsonText(chosen ? JSON.stringify(chosen.schemaDocument, null, 2) : "");
    setFormChangeSummary(chosen?.changeSummary ?? "");
    setPreviewValues({});
  }, []);

  const loadWfVersions = useCallback(async (code: string, pickId?: string) => {
    if (!code) return;
    const rt = requestTypes.find((r) => r.code === code);
    const [res, schemaRes] = await Promise.all([
      apiFetch<{ items: any[] }>(`/admin/catalog/workflow-templates?requestTypeCode=${encodeURIComponent(code)}`),
      rt?.activeFormVersionId
        ? apiFetch<{ schemaDocument: FormSchema }>(`/admin/catalog/form-schemas/${encodeURIComponent(rt.activeFormVersionId)}`).catch(() => null)
        : Promise.resolve(null),
    ]);
    setActiveFormSchemaForWf(schemaRes?.schemaDocument ?? null);
    setWfVersions(res.items);
    const chosen = res.items.find((x) => x.id === pickId) ?? res.items[0] ?? null;
    setSelectedWfVerId(chosen?.id ?? "");
    setWfDoc(chosen ? structuredClone(chosen.templateDocument) : null);
    setWfJsonText(chosen ? JSON.stringify(chosen.templateDocument, null, 2) : "");
    setWfChangeSummary(chosen?.changeSummary ?? "");
  }, [requestTypes]);

  const loadRouting = useCallback(async (code: string) => {
    if (!code) return;
    const res = await apiFetch<{ items: any[] }>(`/admin/catalog/routing-rules?requestTypeCode=${encodeURIComponent(code)}`);
    setRules(res.items.map((r) => ({ ...r })));
    setSimResult(null);
  }, []);

  useEffect(() => {
    if (!selectedTypeCode) return;
    const hint = pendingVerRef.current || undefined;
    pendingVerRef.current = "";
    if (tab === "forms") void loadFormVersions(selectedTypeCode, hint);
    if (tab === "workflows") void loadWfVersions(selectedTypeCode, hint);
    if (tab === "routing") void loadRouting(selectedTypeCode);
  }, [tab, selectedTypeCode, loadFormVersions, loadWfVersions, loadRouting]);

  const currentFormVer = useMemo(() => formVersions.find((v) => v.id === selectedFormVerId) ?? null, [formVersions, selectedFormVerId]);
  const currentWfVer = useMemo(() => wfVersions.find((v) => v.id === selectedWfVerId) ?? null, [wfVersions, selectedWfVerId]);
  const formReadOnly = !canAuthor || currentFormVer?.status === "PUBLISHED";
  const wfReadOnly = !canAuthor || currentWfVer?.status === "PUBLISHED";

  const dagPreview = useMemo(
    () => computeDagLevels(wfDoc?.tasks ?? [], wfDoc?.edges ?? []),
    [wfDoc]
  );

  // ---------------------------------------------------------------------------
  // Request Type handlers
  // ---------------------------------------------------------------------------
  const openCreateType = () => {
    setEditingTypeCode(null);
    setTypeForm({
      code: "",
      title: "",
      description: "",
      assetClass: "FIXED_INCOME",
      defaultSensitivityTier: "PUBLIC_INTERNAL",
      defaultSlaLabel: "8 hrs (4 hrs Critical)",
      initialQueueId: queues[0]?.id ?? "",
      initialSlaPolicyId: slaPolicies[0]?.id ?? "",
      bootstrapStarter: true,
      active: true,
    });
    setShowTypeModal(true);
  };

  const openEditType = (rt: any) => {
    setEditingTypeCode(rt.code);
    setTypeForm({
      code: rt.code,
      title: rt.title,
      description: rt.description ?? "",
      assetClass: rt.assetClass,
      defaultSensitivityTier: rt.defaultSensitivityTier,
      defaultSlaLabel: rt.defaultSlaLabel ?? "",
      initialQueueId: "",
      initialSlaPolicyId: "",
      bootstrapStarter: false,
      active: rt.active,
    });
    setShowTypeModal(true);
  };

  const saveTypeModal = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingTypeCode) {
        await apiFetch(`/admin/catalog/request-types/${encodeURIComponent(editingTypeCode)}`, {
          method: "PATCH",
          body: JSON.stringify({
            title: typeForm.title,
            description: typeForm.description,
            assetClass: typeForm.assetClass,
            defaultSensitivityTier: typeForm.defaultSensitivityTier,
            defaultSlaLabel: typeForm.defaultSlaLabel,
            active: typeForm.active,
          }),
        });
        flash("ok", `Updated request type ${editingTypeCode}.`);
      } else {
        const created = await apiFetch<any>("/admin/catalog/request-types", {
          method: "POST",
          body: JSON.stringify({
            code: typeForm.code,
            title: typeForm.title,
            description: typeForm.description,
            assetClass: typeForm.assetClass,
            defaultSensitivityTier: typeForm.defaultSensitivityTier,
            defaultSlaLabel: typeForm.defaultSlaLabel,
            initialQueueId: typeForm.initialQueueId || undefined,
            initialSlaPolicyId: typeForm.initialSlaPolicyId || undefined,
            bootstrapStarter: typeForm.bootstrapStarter,
          }),
        });
        setSelectedTypeCode(created.code);
        flash("ok", `Created ${created.code}${typeForm.bootstrapStarter ? " with starter v1 form, workflow, and catch-all route." : "."}`);
      }
      setShowTypeModal(false);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleTypeActive = async (rt: any) => {
    try {
      await apiFetch(`/admin/catalog/request-types/${encodeURIComponent(rt.code)}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !rt.active }),
      });
      flash("ok", `${rt.code} ${rt.active ? "deactivated" : "activated"}.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const activateVersion = async (kind: "FORM" | "WORKFLOW", versionId: string) => {
    try {
      await apiFetch(`/admin/catalog/request-types/${encodeURIComponent(selectedTypeCode)}/activate-version`, {
        method: "POST",
        body: JSON.stringify({ kind, versionId }),
      });
      flash("ok", `Activated ${kind.toLowerCase()} version on ${selectedTypeCode}.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  // ---------------------------------------------------------------------------
  // Form Schema Builder handlers
  // ---------------------------------------------------------------------------
  const selectFormVersion = (v: any) => {
    setSelectedFormVerId(v.id);
    setFormDoc(structuredClone(v.schemaDocument));
    setFormJsonText(JSON.stringify(v.schemaDocument, null, 2));
    setFormChangeSummary(v.changeSummary ?? "");
    setPreviewValues({});
    syncUrl("forms", selectedTypeCode, v.id, "push");
  };

  const cloneFormDraft = async () => {
    if (!currentFormVer) return;
    try {
      const created = await apiFetch<any>("/admin/catalog/form-schemas", {
        method: "POST",
        body: JSON.stringify({
          requestTypeCode: selectedTypeCode,
          cloneFromVersionId: currentFormVer.id,
          changeSummary: `Cloned from v${currentFormVer.versionNumber}`,
        }),
      });
      flash("ok", `Created DRAFT v${created.versionNumber} from v${currentFormVer.versionNumber}.`);
      await loadFormVersions(selectedTypeCode, created.id);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const saveFormDraft = async (): Promise<boolean> => {
    if (!currentFormVer || !formDoc) return false;
    let payloadDoc = formDoc;
    if (formMode === "json") {
      try {
        payloadDoc = JSON.parse(formJsonText);
        setFormDoc(payloadDoc);
      } catch (err: any) {
        flash("err", `Invalid JSON: ${err.message}`);
        return false;
      }
    }
    try {
      const updated = await apiFetch<any>(`/admin/catalog/form-schemas/${currentFormVer.id}`, {
        method: "PUT",
        body: JSON.stringify({ changeSummary: formChangeSummary, schemaDocument: payloadDoc }),
      });
      setFormDoc(structuredClone(updated.schemaDocument));
      setFormJsonText(JSON.stringify(updated.schemaDocument, null, 2));
      flash("ok", `Saved form DRAFT v${updated.versionNumber}.`);
      await loadFormVersions(selectedTypeCode, updated.id);
      return true;
    } catch (err: any) {
      flash("err", err.message);
      return false;
    }
  };

  const publishFormDraft = async () => {
    if (!currentFormVer) return;
    const saved = await saveFormDraft();
    if (!saved) return;
    try {
      const pub = await apiFetch<any>(`/admin/catalog/form-schemas/${currentFormVer.id}/publish`, {
        method: "POST",
        body: JSON.stringify({ activate: true }),
      });
      flash("ok", `Published & activated Form v${pub.versionNumber} (immutable).`);
      await Promise.all([loadBase(), loadFormVersions(selectedTypeCode, pub.id)]);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const updateFormDoc = (mutator: (draft: any) => void) => {
    if (!formDoc) return;
    const next = structuredClone(formDoc);
    mutator(next);
    setFormDoc(next);
    setFormJsonText(JSON.stringify(next, null, 2));
  };

  // ---------------------------------------------------------------------------
  // Workflow DAG Builder handlers
  // ---------------------------------------------------------------------------
  const selectWfVersion = (v: any) => {
    setSelectedWfVerId(v.id);
    setWfDoc(structuredClone(v.templateDocument));
    setWfJsonText(JSON.stringify(v.templateDocument, null, 2));
    setWfChangeSummary(v.changeSummary ?? "");
    syncUrl("workflows", selectedTypeCode, v.id, "push");
  };

  const cloneWfDraft = async () => {
    if (!currentWfVer) return;
    try {
      const created = await apiFetch<any>("/admin/catalog/workflow-templates", {
        method: "POST",
        body: JSON.stringify({
          requestTypeCode: selectedTypeCode,
          cloneFromVersionId: currentWfVer.id,
          changeSummary: `Cloned from v${currentWfVer.versionNumber}`,
        }),
      });
      flash("ok", `Created workflow DRAFT v${created.versionNumber}.`);
      await loadWfVersions(selectedTypeCode, created.id);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const saveWfDraft = async (): Promise<boolean> => {
    if (!currentWfVer || !wfDoc) return false;
    let payloadDoc = wfDoc;
    if (wfMode === "json") {
      try {
        payloadDoc = JSON.parse(wfJsonText);
        setWfDoc(payloadDoc);
      } catch (err: any) {
        flash("err", `Invalid JSON: ${err.message}`);
        return false;
      }
    }
    try {
      const updated = await apiFetch<any>(`/admin/catalog/workflow-templates/${currentWfVer.id}`, {
        method: "PUT",
        body: JSON.stringify({ changeSummary: wfChangeSummary, templateDocument: payloadDoc }),
      });
      setWfDoc(structuredClone(updated.templateDocument));
      setWfJsonText(JSON.stringify(updated.templateDocument, null, 2));
      flash("ok", `Saved workflow DRAFT v${updated.versionNumber}.`);
      await loadWfVersions(selectedTypeCode, updated.id);
      return true;
    } catch (err: any) {
      flash("err", err.message);
      return false;
    }
  };

  const publishWfDraft = async () => {
    if (!currentWfVer) return;
    const saved = await saveWfDraft();
    if (!saved) return;
    try {
      const pub = await apiFetch<any>(`/admin/catalog/workflow-templates/${currentWfVer.id}/publish`, {
        method: "POST",
        body: JSON.stringify({ activate: true }),
      });
      flash("ok", `Published & activated Workflow v${pub.versionNumber}.`);
      await Promise.all([loadBase(), loadWfVersions(selectedTypeCode, pub.id)]);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const updateWfDoc = (mutator: (draft: any) => void) => {
    if (!wfDoc) return;
    const next = structuredClone(wfDoc);
    mutator(next);
    setWfDoc(next);
    setWfJsonText(JSON.stringify(next, null, 2));
  };

  // ---------------------------------------------------------------------------
  // Routing Rules & SLA handlers
  // ---------------------------------------------------------------------------
  const moveRule = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= rules.length) return;
    const next = [...rules];
    [next[idx], next[target]] = [next[target], next[idx]];
    setRules(next.map((r, i) => ({ ...r, priorityOrder: r.isCatchAll ? 99 : (i + 1) * 10 })));
  };

  const addRule = () => {
    setRules((prev) => [
      ...prev.filter((r) => !r.isCatchAll),
      {
        priorityOrder: (prev.filter((r) => !r.isCatchAll).length + 1) * 10,
        isCatchAll: false,
        conditionAst: { field: "settlement_venue", op: "eq", value: "DTCC" },
        targetQueueId: queues[0]?.id ?? "",
        acceptanceMode: "DIRECT",
        slaPolicyId: slaPolicies[0]?.id ?? "",
        explanation: "New routing condition",
      },
      ...prev.filter((r) => r.isCatchAll),
    ]);
  };

  const saveRules = async () => {
    try {
      const normalized = rules.map((r, i) => ({
        id: r.id,
        priorityOrder: Number(r.priorityOrder) || (i + 1) * 10,
        isCatchAll: Boolean(r.isCatchAll),
        conditionAst: r.isCatchAll ? {} : r.conditionAst,
        targetQueueId: r.targetQueueId,
        acceptanceMode: r.acceptanceMode,
        slaPolicyId: r.slaPolicyId,
        explanation: r.explanation,
      }));
      const res = await apiFetch<{ items: any[] }>("/admin/catalog/routing-rules", {
        method: "PUT",
        body: JSON.stringify({ requestTypeCode: selectedTypeCode, rules: normalized }),
      });
      setRules(res.items);
      flash("ok", `Saved ${res.items.length} routing rule(s) for ${selectedTypeCode}.`);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const runRouteSim = async () => {
    let payload: Record<string, any> = {};
    try {
      payload = JSON.parse(simPayloadText);
    } catch (err: any) {
      flash("err", `Invalid simulator JSON: ${err.message}`);
      return;
    }
    try {
      const res = await apiFetch<any>("/admin/catalog/routing/evaluate", {
        method: "POST",
        body: JSON.stringify({
          requestTypeCode: selectedTypeCode,
          legalEntityId: simLeId,
          priority: simPriority,
          promotedColumns: payload,
          payload,
        }),
      });
      setSimResult(res);
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openSlaModal = (pol?: any) => {
    if (pol) {
      setEditingSlaId(pol.id);
      setSlaForm({ code: pol.code, businessCalendarCode: pol.businessCalendarCode, priorityTargets: structuredClone(pol.priorityTargets) });
    } else {
      setEditingSlaId(null);
      setSlaForm({
        code: "",
        businessCalendarCode: "TARGET2",
        priorityTargets: {
          LOW: { slaHours: 24, olaHours: 8 },
          MEDIUM: { slaHours: 12, olaHours: 6 },
          HIGH: { slaHours: 8, olaHours: 4 },
          CRITICAL: { slaHours: 4, olaHours: 2 },
        },
      });
    }
    setShowSlaModal(true);
  };

  const saveSla = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingSlaId) {
        await apiFetch(`/admin/catalog/sla-policies/${editingSlaId}`, { method: "PUT", body: JSON.stringify(slaForm) });
        flash("ok", `Updated SLA policy ${slaForm.code}.`);
      } else {
        await apiFetch("/admin/catalog/sla-policies", { method: "POST", body: JSON.stringify(slaForm) });
        flash("ok", `Created SLA policy ${slaForm.code}.`);
      }
      setShowSlaModal(false);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openDocModal = (dt?: any) => {
    if (dt) {
      setEditingDocCode(dt.code);
      setDocForm({
        code: dt.code,
        label: dt.label,
        description: dt.description ?? "",
        category: dt.category ?? "GENERAL",
        allowedMimeTypes: [...(dt.allowedMimeTypes ?? [])],
        maxSizeMb: Math.max(1, Math.round((dt.maxSizeBytes ?? 20971520) / (1024 * 1024))),
        defaultRetentionDays: dt.defaultRetentionDays ?? 2555,
        defaultSensitivityTier: dt.defaultSensitivityTier ?? "CONFIDENTIAL",
        verificationChecklist: structuredClone(dt.verificationChecklist ?? []),
        active: Boolean(dt.active),
      });
    } else {
      setEditingDocCode(null);
      setDocForm({
        code: "",
        label: "",
        description: "",
        category: "GENERAL",
        allowedMimeTypes: fileFormats.filter((f) => f.enabled).map((f) => f.mimeType),
        maxSizeMb: 20,
        defaultRetentionDays: 2555,
        defaultSensitivityTier: "CONFIDENTIAL",
        verificationChecklist: [],
        active: true,
      });
    }
    setShowDocModal(true);
  };

  const saveDocType = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload = {
      code: docForm.code,
      label: docForm.label,
      description: docForm.description,
      category: docForm.category,
      allowedMimeTypes: docForm.allowedMimeTypes,
      maxSizeBytes: Number(docForm.maxSizeMb) * 1024 * 1024,
      defaultRetentionDays: Number(docForm.defaultRetentionDays),
      defaultSensitivityTier: docForm.defaultSensitivityTier,
      verificationChecklist: docForm.verificationChecklist.filter((c: any) => c.checkKey?.trim() && c.label?.trim()),
      active: docForm.active,
    };
    try {
      if (editingDocCode) {
        await apiFetch(`/document-types/${encodeURIComponent(editingDocCode)}`, { method: "PATCH", body: JSON.stringify(payload) });
        flash("ok", `Updated document type ${editingDocCode}.`);
      } else {
        await apiFetch("/document-types", { method: "POST", body: JSON.stringify(payload) });
        flash("ok", `Created document type ${docForm.code.toUpperCase()}.`);
      }
      setShowDocModal(false);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleDocTypeActive = async (dt: any) => {
    try {
      await apiFetch(`/document-types/${encodeURIComponent(dt.code)}`, { method: "PATCH", body: JSON.stringify({ active: !dt.active }) });
      flash("ok", `${dt.code} ${dt.active ? "deactivated" : "activated"}.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleFileFormat = async (fmt: FileFormatPolicy) => {
    try {
      await apiFetch(`/file-formats/${fmt.mimeType}`, { method: "PATCH", body: JSON.stringify({ enabled: !fmt.enabled }) });
      flash("ok", `${fmt.label} (${fmt.mimeType}) ${fmt.enabled ? "disabled" : "enabled"}.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const saveNewFileFormat = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/file-formats", {
        method: "POST",
        body: JSON.stringify({
          mimeType: fmtForm.mimeType.trim().toLowerCase(),
          label: fmtForm.label.trim().toUpperCase(),
          category: fmtForm.category,
          extensions: fmtForm.extensions.split(",").map((s) => s.trim().toLowerCase().replace(/^\./, "")).filter(Boolean),
          validatorKind: fmtForm.validatorKind,
          maxSizeBytes: Number(fmtForm.maxSizeMb) * 1024 * 1024,
          enabled: true,
        }),
      });
      setShowFmtModal(false);
      setFmtForm({ mimeType: "", label: "", category: "OFFICE", extensions: "", validatorKind: "TEXT", maxSizeMb: 50 });
      flash("ok", "File format policy added to document-service.");
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const queueById = useMemo(() => new Map(queues.map((q) => [q.id, q])), [queues]);
  const selectedCal = useMemo(() => calendars.find((c) => c.code === selectedCalCode) ?? null, [calendars, selectedCalCode]);

  const submitNewCalendar = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiFetch<any>("/admin/catalog/business-calendars", {
        method: "POST",
        body: JSON.stringify(calForm),
      });
      setShowCalModal(false);
      setCalForm({ code: "", name: "", timezone: "UTC", openHour: 8, closeHour: 18, workDays: [1, 2, 3, 4, 5] });
      setSelectedCalCode(created.code);
      flash("ok", `Business calendar ${created.code} created.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleCalendarActive = async (cal: any) => {
    try {
      await apiFetch(`/admin/catalog/business-calendars/${encodeURIComponent(cal.code)}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !cal.active }),
      });
      flash("ok", `Calendar ${cal.code} ${!cal.active ? "activated" : "deactivated"}.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const submitAddHoliday = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCal) return;
    try {
      await apiFetch(`/admin/catalog/business-calendars/${encodeURIComponent(selectedCal.code)}/holidays`, {
        method: "POST",
        body: JSON.stringify(holidayForm),
      });
      setHolidayForm({ holidayDate: "", label: "" });
      flash("ok", `Added holiday to ${selectedCal.code}.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const deleteHoliday = async (calCode: string, hid: string) => {
    try {
      await apiFetch(`/admin/catalog/business-calendars/${encodeURIComponent(calCode)}/holidays/${encodeURIComponent(hid)}`, {
        method: "DELETE",
      });
      flash("ok", "Holiday removed.");
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const openReasonModal = (rc?: any) => {
    if (rc) {
      setEditingReasonCode(rc.code);
      setReasonForm({ code: rc.code, label: rc.label, description: rc.description ?? "", sortOrder: rc.sortOrder ?? 100, active: Boolean(rc.active) });
    } else {
      setEditingReasonCode(null);
      setReasonForm({ code: "", label: "", description: "", sortOrder: 100, active: true });
    }
    setShowReasonModal(true);
  };

  const submitReasonCode = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingReasonCode) {
        await apiFetch(`/admin/requests/reassignment-reason-codes/${encodeURIComponent(editingReasonCode)}`, {
          method: "PATCH",
          body: JSON.stringify({
            label: reasonForm.label,
            description: reasonForm.description,
            sortOrder: Number(reasonForm.sortOrder),
            active: reasonForm.active,
          }),
        });
        flash("ok", `Updated reason code ${editingReasonCode}.`);
      } else {
        await apiFetch("/admin/requests/reassignment-reason-codes", {
          method: "POST",
          body: JSON.stringify({
            code: reasonForm.code,
            label: reasonForm.label,
            description: reasonForm.description,
            sortOrder: Number(reasonForm.sortOrder),
          }),
        });
        flash("ok", `Created reason code ${reasonForm.code.toUpperCase()}.`);
      }
      setShowReasonModal(false);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  const toggleReasonActive = async (rc: any) => {
    try {
      await apiFetch(`/admin/requests/reassignment-reason-codes/${encodeURIComponent(rc.code)}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !rc.active }),
      });
      flash("ok", `${rc.code} ${!rc.active ? "enabled" : "disabled"}.`);
      await loadBase();
    } catch (err: any) {
      flash("err", err.message);
    }
  };

  return (
    <div>
      <div className="card row-between">
        <div className="tabs" style={{ marginBottom: 0 }}>
          <button className={`tab ${tab === "types" ? "active" : ""}`} onClick={() => { setTab("types"); syncUrl("types"); }}>
            <Layers size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Request Types ({requestTypes.length})
          </button>
          <button className={`tab ${tab === "forms" ? "active" : ""}`} onClick={() => { setTab("forms"); syncUrl("forms", selectedTypeCode); }}>
            <Edit3 size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Form Builder
          </button>
          <button className={`tab ${tab === "workflows" ? "active" : ""}`} onClick={() => { setTab("workflows"); syncUrl("workflows", selectedTypeCode); }}>
            <GitBranch size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Workflow DAG
          </button>
          <button className={`tab ${tab === "routing" ? "active" : ""}`} onClick={() => { setTab("routing"); syncUrl("routing", selectedTypeCode); }}>
            <Route size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Routing &amp; SLA
          </button>
          <button className={`tab ${tab === "docs" ? "active" : ""}`} onClick={() => { setTab("docs"); syncUrl("docs"); }}>
            <FileText size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Document Types ({documentTypes.length})
          </button>
          <button className={`tab ${tab === "calendars" ? "active" : ""}`} onClick={() => { setTab("calendars"); syncUrl("calendars"); }}>
            <CalendarClock size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Calendars &amp; Codes
          </button>
        </div>
        {tab !== "types" && tab !== "docs" && tab !== "calendars" && (
          <div className="row">
            <span className="muted" style={{ fontSize: 12 }}>Request Type:</span>
            <select className="input input-sm" style={{ width: 240 }} value={selectedTypeCode} onChange={(e) => { const c = e.target.value; setSelectedTypeCode(c); syncUrl(tab, c); }}>
              {requestTypes.map((rt) => (
                <option key={rt.code} value={rt.code}>{rt.code} — {rt.title}</option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* ------------------------------------------------------------------ */}
      {/* TAB 1: REQUEST TYPES                                               */}
      {/* ------------------------------------------------------------------ */}
      {tab === "types" && (
        <div className="card">
          <div className="row-between" style={{ marginBottom: 12 }}>
            <div>
              <h4 className="section-title" style={{ margin: 0 }}>Product &amp; Service Request Catalog</h4>
              <div className="muted" style={{ fontSize: 12 }}>Register new CIB/Capital Markets request types without SQL or code deployments.</div>
            </div>
            {canAuthor && (
              <button className="btn btn-primary btn-sm" onClick={openCreateType}>
                <Plus size={14} /> New Request Type
              </button>
            )}
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Code</th><th>Title</th><th>Asset Class</th><th>Active Form</th><th>Active Workflow</th><th>SLA Target</th><th>Status</th><th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {requestTypes.map((rt) => (
                  <tr key={rt.code}>
                    <td className="mono" style={{ fontWeight: 600 }}>{rt.code}</td>
                    <td>
                      <div>{rt.title}</div>
                      <div className="muted" style={{ fontSize: 11 }}>{rt.description}</div>
                    </td>
                    <td><span className="badge">{rt.assetClass}</span></td>
                    <td><span className="badge badge-info">v{rt.activeFormVersionNumber ?? "—"}</span></td>
                    <td><span className="badge badge-info">v{rt.activeWorkflowVersionNumber ?? "—"}</span></td>
                    <td style={{ fontSize: 12 }}>{rt.defaultSlaLabel || "—"}</td>
                    <td><span className={`badge ${rt.active ? "badge-ok" : "badge-err"}`}>{rt.active ? "Active" : "Inactive"}</span></td>
                    <td>
                      <div className="row" style={{ gap: 4, flexWrap: "wrap" }}>
                        <button className="btn btn-ghost btn-sm" onClick={() => { setSelectedTypeCode(rt.code); setTab("forms"); syncUrl("forms", rt.code); }}>Form</button>
                        <button className="btn btn-ghost btn-sm" onClick={() => { setSelectedTypeCode(rt.code); setTab("workflows"); syncUrl("workflows", rt.code); }}>DAG</button>
                        <button className="btn btn-ghost btn-sm" onClick={() => { setSelectedTypeCode(rt.code); setTab("routing"); syncUrl("routing", rt.code); }}>Routing</button>
                        {canAuthor && (
                          <>
                            <button className="btn btn-ghost btn-sm" onClick={() => openEditType(rt)}><Edit3 size={12} /></button>
                            <button className="btn btn-ghost btn-sm" onClick={() => void toggleTypeActive(rt)}>{rt.active ? "Disable" : "Enable"}</button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* TAB 2: FORM SCHEMA BUILDER (DRAG & DROP STUDIO)                    */}
      {/* ------------------------------------------------------------------ */}
      {tab === "forms" && (
        <div>
          <div className="card row-between">
            <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
              <span className="muted" style={{ fontSize: 12 }}>Version:</span>
              <select
                className="input input-sm"
                style={{ width: 220 }}
                value={selectedFormVerId}
                onChange={(e) => {
                  const found = formVersions.find((v) => v.id === e.target.value);
                  if (found) selectFormVersion(found);
                }}
              >
                {formVersions.map((v) => {
                  const isActive = selectedType?.activeFormVersionId === v.id;
                  return (
                    <option key={v.id} value={v.id}>
                      v{v.versionNumber} — {v.status}{isActive ? " (Active)" : ""}
                    </option>
                  );
                })}
              </select>
              {currentFormVer && (
                <>
                  <span className={`badge ${currentFormVer.status === "PUBLISHED" ? "badge-ok" : "badge-warn"}`}>{currentFormVer.status}</span>
                  {selectedType?.activeFormVersionId === currentFormVer.id && <span className="badge badge-info">Active</span>}
                  {currentFormVer.checksumSha256 && <span className="mono muted" style={{ fontSize: 11 }}>{currentFormVer.checksumSha256.slice(0, 10)}…</span>}
                </>
              )}
              {canAuthor && currentFormVer && (
                <button className="btn btn-ghost btn-sm" onClick={() => void cloneFormDraft()}>
                  <Copy size={12} /> Clone to Draft
                </button>
              )}
              {canAuthor && currentFormVer?.status === "PUBLISHED" && selectedType?.activeFormVersionId !== currentFormVer.id && (
                <button className="btn btn-ghost btn-sm" onClick={() => void activateVersion("FORM", currentFormVer.id)}>
                  Activate v{currentFormVer.versionNumber}
                </button>
              )}
            </div>
            {currentFormVer && (
              <div className="row" style={{ flexWrap: "wrap" }}>
                <button className={`btn btn-sm ${formMode === "visual" ? "btn-primary" : "btn-ghost"}`} onClick={() => setFormMode("visual")}><Edit3 size={12} /> Builder</button>
                <button className={`btn btn-sm ${formMode === "preview" ? "btn-primary" : "btn-ghost"}`} onClick={() => setFormMode("preview")}><Eye size={12} /> Live Preview</button>
                <button className={`btn btn-sm ${formMode === "json" ? "btn-primary" : "btn-ghost"}`} onClick={() => { setFormJsonText(JSON.stringify(formDoc, null, 2)); setFormMode("json"); }}><Code2 size={12} /> JSON</button>
                {!formReadOnly && (
                  <>
                    <button className="btn btn-ghost btn-sm" onClick={() => void saveFormDraft()}><Save size={12} /> Save Draft</button>
                    <button className="btn btn-primary btn-sm" onClick={() => void publishFormDraft()}><UploadCloud size={12} /> Publish &amp; Activate</button>
                  </>
                )}
              </div>
            )}
          </div>

          {formDoc && currentFormVer && !formReadOnly && (
            <div className="card" style={{ padding: "10px 14px" }}>
              <div className="row" style={{ gap: 10 }}>
                <label className="field-label" style={{ margin: 0, whiteSpace: "nowrap" }}>Change Summary</label>
                <input className="input input-sm" value={formChangeSummary} onChange={(e) => setFormChangeSummary(e.target.value)} placeholder="Describe what changed in this form version…" />
              </div>
            </div>
          )}

          {formDoc && currentFormVer && formReadOnly && (
            <div className="banner banner-info">
              <AlertTriangle size={14} />
              <span>This published version is immutable. Click <strong>Clone to Draft</strong> above to drag, drop, and edit fields in a new version.</span>
            </div>
          )}

          {formDoc && currentFormVer && formMode === "visual" && (
            <FormBuilderStudio doc={formDoc} readOnly={formReadOnly} documentTypes={documentTypes} onChange={updateFormDoc} />
          )}

          {formDoc && currentFormVer && formMode === "preview" && (
            <div>
              <div className="banner banner-info"><Eye size={14} /> Interactive runtime preview using <code>DynamicFormRenderer</code> (rules, conditional visibility, and lookups live).</div>
              <DynamicFormRenderer schema={formDoc as FormSchema} values={previewValues} onChange={setPreviewValues} />
            </div>
          )}

          {formDoc && currentFormVer && formMode === "json" && (
            <div className="card">
              <textarea className="input code-editor" rows={28} disabled={formReadOnly} value={formJsonText} onChange={(e) => setFormJsonText(e.target.value)} />
            </div>
          )}
        </div>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* TAB 3: WORKFLOW DAG DESIGNER STUDIO                                */}
      {/* ------------------------------------------------------------------ */}
      {tab === "workflows" && (
        <div>
          <div className="card row-between">
            <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
              <span className="muted" style={{ fontSize: 12 }}>Version:</span>
              <select
                className="input input-sm"
                style={{ width: 220 }}
                value={selectedWfVerId}
                onChange={(e) => {
                  const found = wfVersions.find((v) => v.id === e.target.value);
                  if (found) selectWfVersion(found);
                }}
              >
                {wfVersions.map((v) => {
                  const isActive = selectedType?.activeWorkflowVersionId === v.id;
                  return (
                    <option key={v.id} value={v.id}>
                      v{v.versionNumber} — {v.status}{isActive ? " (Active)" : ""}
                    </option>
                  );
                })}
              </select>
              {currentWfVer && (
                <>
                  <span className={`badge ${currentWfVer.status === "PUBLISHED" ? "badge-ok" : "badge-warn"}`}>{currentWfVer.status}</span>
                  {selectedType?.activeWorkflowVersionId === currentWfVer.id && <span className="badge badge-info">Active</span>}
                  {dagPreview.hasCycle && <span className="badge badge-err"><AlertTriangle size={12} /> Cycle Detected</span>}
                </>
              )}
              {canAuthor && currentWfVer && (
                <button className="btn btn-ghost btn-sm" onClick={() => void cloneWfDraft()}>
                  <Copy size={12} /> Clone to Draft
                </button>
              )}
              {canAuthor && currentWfVer?.status === "PUBLISHED" && selectedType?.activeWorkflowVersionId !== currentWfVer.id && (
                <button className="btn btn-ghost btn-sm" onClick={() => void activateVersion("WORKFLOW", currentWfVer.id)}>
                  Activate v{currentWfVer.versionNumber}
                </button>
              )}
            </div>
            {currentWfVer && (
              <div className="row" style={{ flexWrap: "wrap" }}>
                <button className={`btn btn-sm ${wfMode === "visual" ? "btn-primary" : "btn-ghost"}`} onClick={() => setWfMode("visual")}><GitBranch size={12} /> Designer</button>
                <button className={`btn btn-sm ${wfMode === "json" ? "btn-primary" : "btn-ghost"}`} onClick={() => { setWfJsonText(JSON.stringify(wfDoc, null, 2)); setWfMode("json"); }}><Code2 size={12} /> JSON</button>
                {!wfReadOnly && (
                  <>
                    <button className="btn btn-ghost btn-sm" onClick={() => void saveWfDraft()}><Save size={12} /> Save Draft</button>
                    <button className="btn btn-primary btn-sm" disabled={dagPreview.hasCycle} onClick={() => void publishWfDraft()}><UploadCloud size={12} /> Publish &amp; Activate</button>
                  </>
                )}
              </div>
            )}
          </div>

          {wfDoc && currentWfVer && !wfReadOnly && (
            <div className="card" style={{ padding: "10px 14px" }}>
              <div className="form-grid cols-2">
                <div className="row" style={{ gap: 8 }}>
                  <label className="field-label" style={{ margin: 0, whiteSpace: "nowrap" }}>Workflow Name</label>
                  <input className="input input-sm" value={wfDoc.name ?? ""} onChange={(e) => updateWfDoc((d) => { d.name = e.target.value; })} />
                </div>
                <div className="row" style={{ gap: 8 }}>
                  <label className="field-label" style={{ margin: 0, whiteSpace: "nowrap" }}>Change Summary</label>
                  <input className="input input-sm" value={wfChangeSummary} onChange={(e) => setWfChangeSummary(e.target.value)} placeholder="Describe what changed…" />
                </div>
              </div>
            </div>
          )}

          {wfDoc && currentWfVer && wfReadOnly && (
            <div className="banner banner-info">
              <AlertTriangle size={14} />
              <span>Published workflow versions are immutable. Click <strong>Clone to Draft</strong> above to add steps, wire connections, or adjust SoD rules.</span>
            </div>
          )}

          {wfDoc && currentWfVer && wfMode === "visual" && (
            <WorkflowBuilderStudio
              doc={wfDoc}
              readOnly={wfReadOnly}
              queues={queues}
              documentTypes={documentTypes}
              activeFormSchema={activeFormSchemaForWf}
              onChange={updateWfDoc}
            />
          )}

          {wfDoc && currentWfVer && wfMode === "json" && (
            <div className="card">
              <textarea className="input code-editor" rows={26} disabled={wfReadOnly} value={wfJsonText} onChange={(e) => setWfJsonText(e.target.value)} />
            </div>
          )}
        </div>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* TAB 4: ROUTING RULES & SLA POLICIES                                */}
      {/* ------------------------------------------------------------------ */}
      {tab === "routing" && (
        <>
          <div className="card">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <div>
                <h4 className="section-title" style={{ margin: 0 }}>Ordered Routing Rules — {selectedTypeCode}</h4>
                <div className="muted" style={{ fontSize: 12 }}>First matching rule wins; target team and org unit are resolved authoritatively from <code>org-entitlement-service</code>.</div>
              </div>
              {canManageRouting && (
                <div className="row">
                  <button className="btn btn-ghost btn-sm" onClick={addRule}><Plus size={12} /> Add Rule</button>
                  <button className="btn btn-primary btn-sm" onClick={() => void saveRules()}><Save size={12} /> Save Ruleset</button>
                </div>
              )}
            </div>

            {rules.map((r, idx) => (
              <div key={`${r.id ?? idx}-${idx}`} className="task-item">
                <div className="row-between" style={{ marginBottom: 6 }}>
                  <div className="row">
                    <span className="badge mono">#{r.priorityOrder}</span>
                    <label className="row" style={{ fontSize: 12 }}>
                      <input
                        type="checkbox"
                        disabled={!canManageRouting}
                        checked={Boolean(r.isCatchAll)}
                        onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, isCatchAll: e.target.checked, priorityOrder: e.target.checked ? 99 : x.priorityOrder } : x)))}
                      />
                      Catch-all fallback
                    </label>
                  </div>
                  {canManageRouting && (
                    <div className="row" style={{ gap: 4 }}>
                      <button className="btn btn-ghost btn-sm" disabled={idx === 0} onClick={() => moveRule(idx, -1)}><ArrowUp size={12} /></button>
                      <button className="btn btn-ghost btn-sm" disabled={idx === rules.length - 1} onClick={() => moveRule(idx, 1)}><ArrowDown size={12} /></button>
                      <button className="icon-btn" onClick={() => setRules((prev) => prev.filter((_, i) => i !== idx))}><Trash2 size={14} /></button>
                    </div>
                  )}
                </div>

                {!r.isCatchAll && (
                  <div className="row" style={{ flexWrap: "wrap", marginBottom: 6 }}>
                    <span className="badge">IF</span>
                    <input className="input input-sm mono" style={{ width: 170 }} disabled={!canManageRouting} value={r.conditionAst?.field ?? ""} onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, conditionAst: { ...(x.conditionAst ?? {}), field: e.target.value } } : x)))} placeholder="settlement_venue" />
                    <select className="input input-sm" style={{ width: 105 }} disabled={!canManageRouting} value={r.conditionAst?.op ?? "eq"} onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, conditionAst: { ...(x.conditionAst ?? {}), op: e.target.value } } : x)))}>
                      {AST_OPS.map((op) => <option key={op} value={op}>{op}</option>)}
                    </select>
                    <input className="input input-sm mono" style={{ width: 210 }} disabled={!canManageRouting} value={formatRuleValue(r.conditionAst?.value)} onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, conditionAst: { ...(x.conditionAst ?? {}), value: parseRuleValue(x.conditionAst?.op ?? "eq", e.target.value) } } : x)))} placeholder="DTCC, FEDWIRE" />
                  </div>
                )}

                <div className="form-grid cols-3">
                  <div>
                    <label className="field-label">Target Queue</label>
                    <select className="input input-sm" disabled={!canManageRouting} value={r.targetQueueId} onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, targetQueueId: e.target.value } : x)))}>
                      {queues.map((q) => <option key={q.id} value={q.id}>{q.code} — {q.name}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="field-label">Acceptance &amp; SLA Policy</label>
                    <div className="row">
                      <select className="input input-sm" disabled={!canManageRouting} value={r.acceptanceMode} onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, acceptanceMode: e.target.value } : x)))}>
                        <option value="DIRECT">DIRECT</option>
                        <option value="ACCEPT_REQUIRED">ACCEPT_REQUIRED</option>
                      </select>
                      <select className="input input-sm" disabled={!canManageRouting} value={r.slaPolicyId} onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, slaPolicyId: e.target.value } : x)))}>
                        {slaPolicies.map((sp) => <option key={sp.id} value={sp.id}>{sp.code} ({sp.businessCalendarCode})</option>)}
                      </select>
                    </div>
                  </div>
                  <div>
                    <label className="field-label">Explanation</label>
                    <input className="input input-sm" disabled={!canManageRouting} value={r.explanation} onChange={(e) => setRules((prev) => prev.map((x, i) => (i === idx ? { ...x, explanation: e.target.value } : x)))} />
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* Dry-Run Simulator */}
          <div className="card">
            <h4 className="section-title">Dry-Run Routing Simulator</h4>
            <div className="form-grid cols-3" style={{ marginBottom: 8 }}>
              <div>
                <label className="field-label">Legal Entity</label>
                <select className="input input-sm" value={simLeId} onChange={(e) => setSimLeId(e.target.value)}>
                  {legalEntities.map((le) => <option key={le.value} value={le.value}>{le.label}</option>)}
                </select>
              </div>
              <div>
                <label className="field-label">Priority</label>
                <select className="input input-sm" value={simPriority} onChange={(e) => setSimPriority(e.target.value)}>
                  {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </div>
              <div style={{ display: "flex", alignItems: "flex-end" }}>
                <button className="btn btn-primary btn-sm" onClick={() => void runRouteSim()}><Play size={13} /> Evaluate Routing</button>
              </div>
            </div>
            <textarea className="input code-editor" rows={4} value={simPayloadText} onChange={(e) => setSimPayloadText(e.target.value)} />
            {simResult && (
              <div className="banner banner-ok" style={{ marginTop: 10 }}>
                <CheckCircle2 size={15} />
                <div>
                  <strong>{queueById.get(simResult.targetQueueId)?.code ?? simResult.targetQueueId}</strong>{" "}
                  <span className="badge">{simResult.acceptanceMode}</span>{" "}
                  <span className="badge">{simResult.businessCalendarCode}</span>{" "}
                  — {simResult.matchedRuleExplanation}
                  <div className="muted" style={{ fontSize: 11 }}>
                    SLA Due: {new Date(simResult.slaDueAt).toLocaleString()} · OLA Due: {new Date(simResult.olaDueAt).toLocaleString()}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* SLA Policies */}
          <div className="card">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <h4 className="section-title" style={{ margin: 0 }}>SLA Policies ({slaPolicies.length})</h4>
              {canManageRouting && <button className="btn btn-ghost btn-sm" onClick={() => openSlaModal()}><Plus size={12} /> New SLA Policy</button>}
            </div>
            <table className="data-table">
              <thead><tr><th>Code</th><th>Calendar</th><th>LOW</th><th>MEDIUM</th><th>HIGH</th><th>CRITICAL</th><th></th></tr></thead>
              <tbody>
                {slaPolicies.map((sp) => (
                  <tr key={sp.id}>
                    <td className="mono" style={{ fontWeight: 600 }}>{sp.code}</td>
                    <td><span className="badge badge-info">{sp.businessCalendarCode}</span></td>
                    {PRIORITIES.map((p) => (
                      <td key={p} className="mono" style={{ fontSize: 11.5 }}>
                        {sp.priorityTargets?.[p]?.slaHours ?? "—"}h / {sp.priorityTargets?.[p]?.olaHours ?? "—"}h
                      </td>
                    ))}
                    <td>
                      {canManageRouting && <button className="btn btn-ghost btn-sm" onClick={() => openSlaModal(sp)}><Edit3 size={12} /></button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Create / Edit Request Type Modal */}
      {showTypeModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>{editingTypeCode ? `Edit ${editingTypeCode}` : "New Request Type"}</h3>
            <form onSubmit={saveTypeModal}>
              {!editingTypeCode && (
                <div className="field" style={{ marginBottom: 10 }}>
                  <label className="field-label">Code (DOMAIN.TYPE) <span className="req">*</span></label>
                  <input className="input mono" required placeholder="CM.CORP_ACTION" value={typeForm.code} onChange={(e) => setTypeForm({ ...typeForm, code: e.target.value.toUpperCase() })} />
                </div>
              )}
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Title <span className="req">*</span></label>
                <input className="input" required value={typeForm.title} onChange={(e) => setTypeForm({ ...typeForm, title: e.target.value })} />
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Description</label>
                <textarea className="input" rows={2} value={typeForm.description} onChange={(e) => setTypeForm({ ...typeForm, description: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Asset Class</label>
                  <input className="input mono" required value={typeForm.assetClass} onChange={(e) => setTypeForm({ ...typeForm, assetClass: e.target.value.toUpperCase() })} />
                </div>
                <div className="field">
                  <label className="field-label">Sensitivity Tier</label>
                  <select className="input" value={typeForm.defaultSensitivityTier} onChange={(e) => setTypeForm({ ...typeForm, defaultSensitivityTier: e.target.value })}>
                    {sensitivityTiers.map((t) => <option key={t.value} value={t.value}>{t.value} — {t.label}</option>)}
                    {!sensitivityTiers.some((t) => t.value === typeForm.defaultSensitivityTier) && (
                      <option value={typeForm.defaultSensitivityTier}>{typeForm.defaultSensitivityTier}</option>
                    )}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Default SLA Label</label>
                <input className="input" value={typeForm.defaultSlaLabel} onChange={(e) => setTypeForm({ ...typeForm, defaultSlaLabel: e.target.value })} />
              </div>
              {!editingTypeCode && (
                <>
                  <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                    <div className="field">
                      <label className="field-label">Initial Catch-All Queue</label>
                      <select className="input" value={typeForm.initialQueueId} onChange={(e) => setTypeForm({ ...typeForm, initialQueueId: e.target.value })}>
                        {queues.map((q) => <option key={q.id} value={q.id}>{q.code}</option>)}
                      </select>
                    </div>
                    <div className="field">
                      <label className="field-label">Default SLA Policy</label>
                      <select className="input" value={typeForm.initialSlaPolicyId} onChange={(e) => setTypeForm({ ...typeForm, initialSlaPolicyId: e.target.value })}>
                        {slaPolicies.map((sp) => <option key={sp.id} value={sp.id}>{sp.code}</option>)}
                      </select>
                    </div>
                  </div>
                  <label className="row" style={{ fontSize: 12.5, marginBottom: 14 }}>
                    <input type="checkbox" checked={typeForm.bootstrapStarter} onChange={(e) => setTypeForm({ ...typeForm, bootstrapStarter: e.target.checked })} />
                    Bootstrap starter v1 form (with blended Account lookup), v1 workflow DAG, and catch-all route
                  </label>
                </>
              )}
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowTypeModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">{editingTypeCode ? "Save Changes" : "Create Request Type"}</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* TAB 5: DOCUMENT TYPES REGISTRY (owned by document-service)         */}
      {/* ------------------------------------------------------------------ */}
      {tab === "docs" && (
        <>
          <div className="card">
            <div className="row-between" style={{ marginBottom: 12 }}>
              <div>
                <h4 className="section-title" style={{ margin: 0 }}>Document Types Registry</h4>
                <div className="muted" style={{ fontSize: 12 }}>Canonical types owned by <code>document-service</code> — enforces MIME types, max file size, retention, sensitivity, and default verification checklists.</div>
              </div>
              {canManageDocTypes && (
                <button className="btn btn-primary btn-sm" onClick={() => openDocModal()}>
                  <Plus size={14} /> New Document Type
                </button>
              )}
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Code</th><th>Label</th><th>Category</th><th>Allowed Types</th><th>Max Size</th><th>Retention</th><th>Sensitivity</th><th>Checklist</th><th>Status</th><th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {documentTypes.map((dt) => (
                    <tr key={dt.code}>
                      <td className="mono" style={{ fontWeight: 600 }}>{dt.code}</td>
                      <td>
                        <div>{dt.label}</div>
                        {dt.description && <div className="muted" style={{ fontSize: 11 }}>{dt.description}</div>}
                      </td>
                      <td><span className="badge">{dt.category}</span></td>
                      <td style={{ fontSize: 11 }}>
                        {formatMimeLabels(dt.allowedMimeTypes ?? [], fileFormats)}
                      </td>
                      <td className="mono">{Math.round((dt.maxSizeBytes ?? 0) / (1024 * 1024))} MB</td>
                      <td className="mono">{dt.defaultRetentionDays}d</td>
                      <td><span className={`badge ${dt.defaultSensitivityTier === "PII_SENSITIVE" ? "badge-warn" : ""}`}>{dt.defaultSensitivityTier}</span></td>
                      <td className="mono">{(dt.verificationChecklist ?? []).length}</td>
                      <td><span className={`badge ${dt.active ? "badge-ok" : "badge-err"}`}>{dt.active ? "Active" : "Inactive"}</span></td>
                      <td>
                        {canManageDocTypes && (
                          <div className="row" style={{ gap: 4 }}>
                            <button className="btn btn-ghost btn-sm" onClick={() => openDocModal(dt)}><Edit3 size={12} /></button>
                            <button className="btn btn-ghost btn-sm" onClick={() => void toggleDocTypeActive(dt)}>{dt.active ? "Disable" : "Enable"}</button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <div className="row-between" style={{ marginBottom: 12 }}>
              <div>
                <h4 className="section-title" style={{ margin: 0 }}>Global Allowed File Formats ({fileFormats.filter((f) => f.enabled).length} enabled)</h4>
                <div className="muted" style={{ fontSize: 12 }}>Centralized upload policy in <code>document-service</code> — drives MIME normalization, magic-byte inspection, and all frontend file pickers.</div>
              </div>
              {canManageDocTypes && (
                <button className="btn btn-ghost btn-sm" onClick={() => setShowFmtModal(true)}>
                  <Plus size={14} /> Add File Format
                </button>
              )}
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr><th>Label</th><th>MIME Type</th><th>Category</th><th>Extensions</th><th>Validator</th><th>Max Size</th><th>Status</th><th>Action</th></tr>
                </thead>
                <tbody>
                  {fileFormats.map((f) => (
                    <tr key={f.mimeType}>
                      <td><strong>{f.label}</strong></td>
                      <td className="mono" style={{ fontSize: 11.5 }}>{f.mimeType}</td>
                      <td><span className="badge">{f.category}</span></td>
                      <td className="mono" style={{ fontSize: 11.5 }}>{(f.extensions ?? []).map((e) => `.${e}`).join(", ")}</td>
                      <td><span className="badge badge-info">{f.validatorKind}</span></td>
                      <td className="mono">{Math.round((f.maxSizeBytes ?? 0) / (1024 * 1024))} MB</td>
                      <td><span className={`badge ${f.enabled ? "badge-ok" : "badge-err"}`}>{f.enabled ? "Enabled" : "Disabled"}</span></td>
                      <td>
                        {canManageDocTypes && (
                          <button className="btn btn-ghost btn-sm" onClick={() => void toggleFileFormat(f)}>{f.enabled ? "Disable" : "Enable"}</button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* Create / Edit Document Type Modal */}
      {showDocModal && (
        <div className="modal-backdrop">
          <div className="modal" style={{ maxWidth: 620 }}>
            <h3 style={{ marginTop: 0 }}>{editingDocCode ? `Edit Document Type ${editingDocCode}` : "New Document Type"}</h3>
            <form onSubmit={saveDocType}>
              {!editingDocCode && (
                <div className="field" style={{ marginBottom: 10 }}>
                  <label className="field-label">Code (UPPER_SNAKE_CASE) <span className="req">*</span></label>
                  <input className="input mono" required pattern="^[A-Z0-9_]{2,64}$" placeholder="POWER_OF_ATTORNEY" value={docForm.code} onChange={(e) => setDocForm({ ...docForm, code: e.target.value.toUpperCase() })} />
                </div>
              )}
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Label <span className="req">*</span></label>
                  <input className="input" required value={docForm.label} onChange={(e) => setDocForm({ ...docForm, label: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Category</label>
                  <input className="input mono" value={docForm.category} onChange={(e) => setDocForm({ ...docForm, category: e.target.value.toUpperCase() })} />
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Description</label>
                <textarea className="input" rows={2} value={docForm.description} onChange={(e) => setDocForm({ ...docForm, description: e.target.value })} />
              </div>
              <div className="form-grid cols-3" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Max Size (MB)</label>
                  <input className="input" type="number" min={1} max={50} value={docForm.maxSizeMb} onChange={(e) => setDocForm({ ...docForm, maxSizeMb: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label className="field-label">Retention (days)</label>
                  <input className="input" type="number" min={1} max={36500} value={docForm.defaultRetentionDays} onChange={(e) => setDocForm({ ...docForm, defaultRetentionDays: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label className="field-label">Sensitivity</label>
                  <select className="input" value={docForm.defaultSensitivityTier} onChange={(e) => setDocForm({ ...docForm, defaultSensitivityTier: e.target.value })}>
                    {sensitivityTiers.map((t) => <option key={t.value} value={t.value}>{t.value} — {t.label}</option>)}
                    {!sensitivityTiers.some((t) => t.value === docForm.defaultSensitivityTier) && (
                      <option value={docForm.defaultSensitivityTier}>{docForm.defaultSensitivityTier}</option>
                    )}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <div className="row-between" style={{ marginBottom: 4 }}>
                  <label className="field-label" style={{ margin: 0 }}>Allowed File Types</label>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setDocForm({ ...docForm, allowedMimeTypes: fileFormats.filter((f) => f.enabled).map((f) => f.mimeType) })}
                  >
                    Select All
                  </button>
                </div>
                <div className="row" style={{ flexWrap: "wrap", gap: 10 }}>
                  {fileFormats.filter((f) => f.enabled || docForm.allowedMimeTypes.includes(f.mimeType)).map((m) => {
                    const checked = docForm.allowedMimeTypes.includes(m.mimeType);
                    return (
                      <label key={m.mimeType} className="row" style={{ fontSize: 12 }} title={m.mimeType}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => setDocForm({
                            ...docForm,
                            allowedMimeTypes: checked
                              ? docForm.allowedMimeTypes.filter((x: string) => x !== m.mimeType)
                              : [...docForm.allowedMimeTypes, m.mimeType],
                          })}
                        />
                        {m.label}
                      </label>
                    );
                  })}
                </div>
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <div className="row-between" style={{ marginBottom: 4 }}>
                  <label className="field-label" style={{ margin: 0 }}>Default Verification Checklist</label>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setDocForm({
                      ...docForm,
                      verificationChecklist: [...docForm.verificationChecklist, { checkKey: `check_${docForm.verificationChecklist.length + 1}`, label: "" }],
                    })}
                  >
                    <Plus size={11} /> Add Check
                  </button>
                </div>
                {docForm.verificationChecklist.map((c: any, idx: number) => (
                  <div key={idx} className="row" style={{ gap: 6, marginBottom: 4 }}>
                    <input className="input input-sm mono" style={{ maxWidth: 160 }} placeholder="check_key" value={c.checkKey} onChange={(e) => setDocForm({
                      ...docForm,
                      verificationChecklist: docForm.verificationChecklist.map((x: any, i: number) => (i === idx ? { ...x, checkKey: e.target.value } : x)),
                    })} />
                    <input className="input input-sm" placeholder="Verification instruction…" value={c.label} onChange={(e) => setDocForm({
                      ...docForm,
                      verificationChecklist: docForm.verificationChecklist.map((x: any, i: number) => (i === idx ? { ...x, label: e.target.value } : x)),
                    })} />
                    <button type="button" className="icon-btn" onClick={() => setDocForm({
                      ...docForm,
                      verificationChecklist: docForm.verificationChecklist.filter((_: any, i: number) => i !== idx),
                    })}><Trash2 size={12} /></button>
                  </div>
                ))}
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowDocModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">{editingDocCode ? "Save Changes" : "Create Document Type"}</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Add File Format Policy Modal */}
      {showFmtModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>Add Allowed File Format</h3>
            <form onSubmit={saveNewFileFormat}>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">MIME Type <span className="req">*</span></label>
                <input className="input mono" required placeholder="application/vnd.ms-outlook" value={fmtForm.mimeType} onChange={(e) => setFmtForm({ ...fmtForm, mimeType: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Short Label <span className="req">*</span></label>
                  <input className="input mono" required placeholder="MSG" value={fmtForm.label} onChange={(e) => setFmtForm({ ...fmtForm, label: e.target.value.toUpperCase() })} />
                </div>
                <div className="field">
                  <label className="field-label">Category</label>
                  <select className="input" value={fmtForm.category} onChange={(e) => setFmtForm({ ...fmtForm, category: e.target.value })}>
                    {["DOCUMENT", "IMAGE", "TEXT", "OFFICE", "OPENDOCUMENT"].map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </div>
              </div>
              <div className="form-grid cols-3" style={{ marginBottom: 14 }}>
                <div className="field">
                  <label className="field-label">Extensions</label>
                  <input className="input mono" placeholder="msg, eml" value={fmtForm.extensions} onChange={(e) => setFmtForm({ ...fmtForm, extensions: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">Magic-Byte Validator</label>
                  <select className="input" value={fmtForm.validatorKind} onChange={(e) => setFmtForm({ ...fmtForm, validatorKind: e.target.value })}>
                    {["PDF", "PNG", "JPEG", "ZIP", "OLE2", "RTF", "TEXT"].map((v) => <option key={v} value={v}>{v}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">Max Size (MB)</label>
                  <input className="input" type="number" min={1} max={50} value={fmtForm.maxSizeMb} onChange={(e) => setFmtForm({ ...fmtForm, maxSizeMb: Number(e.target.value) })} />
                </div>
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowFmtModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Format</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* TAB 6: BUSINESS CALENDARS (catalog) & REASSIGN REASON CODES (req)  */}
      {/* ------------------------------------------------------------------ */}
      {tab === "calendars" && (
        <>
          <div className="split">
            <div className="card">
              <div className="row-between" style={{ marginBottom: 10 }}>
                <div>
                  <h4 className="section-title" style={{ margin: 0 }}>Business Calendars ({calendars.length})</h4>
                  <div className="muted" style={{ fontSize: 11.5 }}>Owned by <code>catalog-config-service</code></div>
                </div>
                {canManageRouting && (
                  <button className="btn btn-primary btn-sm" onClick={() => setShowCalModal(true)}>
                    <Plus size={13} /> New Calendar
                  </button>
                )}
              </div>
              {calendars.map((c) => (
                <div
                  key={c.code}
                  className="task-item row-between clickable"
                  style={{ borderLeft: c.code === selectedCalCode ? "3px solid #0b66c3" : "3px solid transparent" }}
                  onClick={() => setSelectedCalCode(c.code)}
                >
                  <div>
                    <strong className="mono">{c.code}</strong> — {c.name}
                    <div className="muted" style={{ fontSize: 11 }}>
                      {c.timezone} · {String(c.openHour).padStart(2, "0")}:00–{String(c.closeHour).padStart(2, "0")}:00 · {(c.holidays ?? []).length} holidays
                    </div>
                  </div>
                  <div className="row" style={{ gap: 6 }}>
                    <span className={`badge ${c.active ? "badge-ok" : "badge-err"}`}>{c.active ? "Active" : "Inactive"}</span>
                    {canManageRouting && (
                      <button
                        className="btn btn-ghost btn-sm"
                        onClick={(e) => { e.stopPropagation(); void toggleCalendarActive(c); }}
                      >
                        {c.active ? "Disable" : "Enable"}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div className="card">
              {selectedCal ? (
                <>
                  <h4 className="section-title" style={{ marginTop: 0 }}>
                    Holidays — <span className="mono">{selectedCal.code}</span>
                  </h4>
                  {canManageRouting && (
                    <form className="row" style={{ marginBottom: 12 }} onSubmit={submitAddHoliday}>
                      <input className="input input-sm" type="date" required style={{ maxWidth: 155 }} value={holidayForm.holidayDate} onChange={(e) => setHolidayForm({ ...holidayForm, holidayDate: e.target.value })} />
                      <input className="input input-sm" required placeholder="Holiday name (e.g. Good Friday)" value={holidayForm.label} onChange={(e) => setHolidayForm({ ...holidayForm, label: e.target.value })} />
                      <button type="submit" className="btn btn-primary btn-sm"><Plus size={13} /> Add</button>
                    </form>
                  )}
                  <table className="data-table">
                    <thead><tr><th>Date</th><th>Label</th><th></th></tr></thead>
                    <tbody>
                      {(selectedCal.holidays ?? []).map((h: any) => (
                        <tr key={h.id}>
                          <td className="mono">{h.holidayDate}</td>
                          <td>{h.label}</td>
                          <td style={{ textAlign: "right" }}>
                            {canManageRouting && (
                              <button className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => void deleteHoliday(selectedCal.code, h.id)}>
                                <Trash2 size={12} />
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {(selectedCal.holidays ?? []).length === 0 && (
                        <tr><td colSpan={3} className="muted center">No holidays configured.</td></tr>
                      )}
                    </tbody>
                  </table>
                </>
              ) : (
                <div className="muted">Select a calendar to manage holiday dates.</div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <div>
                <h4 className="section-title" style={{ margin: 0 }}>Reassignment Reason Codes ({reasonCodes.length})</h4>
                <div className="muted" style={{ fontSize: 11.5 }}>Owned by <code>request-service</code> — validated on every cross-team reassignment and used in the Reassign modal.</div>
              </div>
              {canManageRouting && (
                <button className="btn btn-primary btn-sm" onClick={() => openReasonModal()}>
                  <Plus size={13} /> New Reason Code
                </button>
              )}
            </div>
            <table className="data-table">
              <thead><tr><th>Code</th><th>Label</th><th>Description</th><th>Order</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {reasonCodes.map((rc) => (
                  <tr key={rc.code}>
                    <td className="mono" style={{ fontWeight: 600 }}>{rc.code}</td>
                    <td>{rc.label}</td>
                    <td className="muted" style={{ fontSize: 12 }}>{rc.description || "—"}</td>
                    <td className="mono">{rc.sortOrder}</td>
                    <td><span className={`badge ${rc.active ? "badge-ok" : "badge-err"}`}>{rc.active ? "Active" : "Inactive"}</span></td>
                    <td>
                      {canManageRouting && (
                        <div className="row" style={{ gap: 4 }}>
                          <button className="btn btn-ghost btn-sm" onClick={() => openReasonModal(rc)}><Edit3 size={12} /> Edit</button>
                          <button className="btn btn-ghost btn-sm" onClick={() => void toggleReasonActive(rc)}>{rc.active ? "Disable" : "Enable"}</button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Create / Edit SLA Policy Modal */}
      {showSlaModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>{editingSlaId ? `Edit SLA Policy ${slaForm.code}` : "New SLA Policy"}</h3>
            <form onSubmit={saveSla}>
              <div className="form-grid cols-2" style={{ marginBottom: 12 }}>
                <div className="field">
                  <label className="field-label">Code <span className="req">*</span></label>
                  <input className="input mono" required value={slaForm.code} onChange={(e) => setSlaForm({ ...slaForm, code: e.target.value.toUpperCase() })} placeholder="SLA_CORP_ACTION" />
                </div>
                <div className="field">
                  <label className="field-label">Business Calendar</label>
                  <select className="input" value={slaForm.businessCalendarCode} onChange={(e) => setSlaForm({ ...slaForm, businessCalendarCode: e.target.value })}>
                    {calendars.filter((c) => c.active).map((c) => <option key={c.code} value={c.code}>{c.code} — {c.name}</option>)}
                    {!calendars.some((c) => c.code === slaForm.businessCalendarCode) && (
                      <option value={slaForm.businessCalendarCode}>{slaForm.businessCalendarCode}</option>
                    )}
                  </select>
                </div>
              </div>
              <table className="mini-table" style={{ marginBottom: 14 }}>
                <thead><tr><th>Priority</th><th>SLA Hours</th><th>OLA Hours</th></tr></thead>
                <tbody>
                  {PRIORITIES.map((p) => (
                    <tr key={p}>
                      <td className="mono">{p}</td>
                      <td>
                        <input className="input input-sm" type="number" step="0.5" min={0.25} value={slaForm.priorityTargets[p]?.slaHours ?? 8} onChange={(e) => setSlaForm({ ...slaForm, priorityTargets: { ...slaForm.priorityTargets, [p]: { ...slaForm.priorityTargets[p], slaHours: Number(e.target.value) } } })} />
                      </td>
                      <td>
                        <input className="input input-sm" type="number" step="0.5" min={0.25} value={slaForm.priorityTargets[p]?.olaHours ?? 4} onChange={(e) => setSlaForm({ ...slaForm, priorityTargets: { ...slaForm.priorityTargets, [p]: { ...slaForm.priorityTargets[p], olaHours: Number(e.target.value) } } })} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowSlaModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Policy</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showCalModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>New Business Calendar</h3>
            <form onSubmit={submitNewCalendar}>
              <div className="form-grid cols-2" style={{ marginBottom: 10 }}>
                <div className="field">
                  <label className="field-label">Code *</label>
                  <input className="input mono" required placeholder="UK_LON" value={calForm.code} onChange={(e) => setCalForm({ ...calForm, code: e.target.value.toUpperCase() })} />
                </div>
                <div className="field">
                  <label className="field-label">Timezone *</label>
                  <input className="input mono" required placeholder="Europe/London" value={calForm.timezone} onChange={(e) => setCalForm({ ...calForm, timezone: e.target.value })} />
                </div>
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Name *</label>
                <input className="input" required placeholder="London Banking Calendar" value={calForm.name} onChange={(e) => setCalForm({ ...calForm, name: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 14 }}>
                <div className="field">
                  <label className="field-label">Open Hour (0–23)</label>
                  <input className="input" type="number" min={0} max={23} value={calForm.openHour} onChange={(e) => setCalForm({ ...calForm, openHour: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label className="field-label">Close Hour (1–24)</label>
                  <input className="input" type="number" min={1} max={24} value={calForm.closeHour} onChange={(e) => setCalForm({ ...calForm, closeHour: Number(e.target.value) })} />
                </div>
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowCalModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Calendar</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showReasonModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3 style={{ marginTop: 0 }}>{editingReasonCode ? `Edit Reason Code ${editingReasonCode}` : "New Reassignment Reason Code"}</h3>
            <form onSubmit={submitReasonCode}>
              {!editingReasonCode && (
                <div className="field" style={{ marginBottom: 10 }}>
                  <label className="field-label">Code *</label>
                  <input className="input mono" required placeholder="REGULATORY_HOLD" value={reasonForm.code} onChange={(e) => setReasonForm({ ...reasonForm, code: e.target.value.toUpperCase() })} />
                </div>
              )}
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Label *</label>
                <input className="input" required placeholder="Regulatory Hold" value={reasonForm.label} onChange={(e) => setReasonForm({ ...reasonForm, label: e.target.value })} />
              </div>
              <div className="field" style={{ marginBottom: 10 }}>
                <label className="field-label">Description</label>
                <textarea className="input" rows={2} value={reasonForm.description} onChange={(e) => setReasonForm({ ...reasonForm, description: e.target.value })} />
              </div>
              <div className="form-grid cols-2" style={{ marginBottom: 14 }}>
                <div className="field">
                  <label className="field-label">Sort Order</label>
                  <input className="input" type="number" min={0} max={9999} value={reasonForm.sortOrder} onChange={(e) => setReasonForm({ ...reasonForm, sortOrder: Number(e.target.value) })} />
                </div>
                {editingReasonCode && (
                  <label className="row" style={{ fontSize: 13, marginTop: 20, cursor: "pointer" }}>
                    <input type="checkbox" checked={reasonForm.active} onChange={(e) => setReasonForm({ ...reasonForm, active: e.target.checked })} /> Active
                  </label>
                )}
              </div>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowReasonModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Reason Code</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
