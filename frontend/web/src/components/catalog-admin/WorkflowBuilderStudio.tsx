import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  FileSearch,
  FileUp,
  GitFork,
  Link2,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { AstPredicate, evalPredicate, FormSchema } from "../dynamic-form/astEval";
import { apiFetch } from "../../api/client";

interface Props {
  doc: any;
  readOnly: boolean;
  queues: any[];
  documentTypes?: any[];
  activeFormSchema: FormSchema | null;
  onChange: (mutator: (draft: any) => void) => void;
}

type InspectorTab = "step" | "health";

const TASK_TYPES = [
  "ACTION",
  "CLIENT_DOC_COLLECTION",
  "DOC_VERIFICATION",
  "FOUR_EYES_APPROVAL",
  "EXTERNAL_SYSTEM_UPDATE",
  "RECONCILIATION",
  "NOTIFICATION_STEP",
] as const;

const AST_OPS = ["eq", "neq", "in", "notIn", "gt", "gte", "lt", "lte", "isEmpty", "notEmpty", "matches"];

const TYPE_META: Record<string, { label: string; short: string; color: string; icon: React.ReactNode }> = {
  ACTION: { label: "Action Step", short: "ACTION", color: "#0b66c3", icon: <Play size={13} /> },
  CLIENT_DOC_COLLECTION: { label: "Client Doc Collection", short: "CLIENT DOC", color: "#b45309", icon: <FileUp size={13} /> },
  DOC_VERIFICATION: { label: "Doc Verification", short: "DOC VERIFY", color: "#0f766e", icon: <FileSearch size={13} /> },
  FOUR_EYES_APPROVAL: { label: "Four-Eyes Approval", short: "FOUR-EYES", color: "#b91c1c", icon: <ShieldAlert size={13} /> },
  EXTERNAL_SYSTEM_UPDATE: { label: "External System Update", short: "EXT UPDATE", color: "#475569", icon: <RefreshCw size={13} /> },
  RECONCILIATION: { label: "Reconciliation", short: "RECONCILE", color: "#15803d", icon: <ClipboardCheck size={13} /> },
  NOTIFICATION_STEP: { label: "Notification Step", short: "NOTIFY", color: "#6d28d9", icon: <Bell size={13} /> },
};

interface HealthIssue {
  severity: "error" | "warn";
  message: string;
  taskCode?: string;
}

interface PortCoords {
  inX: number;
  inY: number;
  outX: number;
  outY: number;
  bottomX: number;
  bottomY: number;
}

function uniqueTaskCode(prefix: string, existing: Set<string>): string {
  const clean = prefix.toUpperCase().replace(/[^A-Z0-9_]/g, "_");
  let n = existing.size + 1;
  let candidate = `T${n}_${clean}`;
  while (existing.has(candidate)) {
    n += 1;
    candidate = `T${n}_${clean}`;
  }
  return candidate;
}

function collectConditionFields(pred: AstPredicate | undefined, out: Set<string>): void {
  if (!pred) return;
  if (pred.all) pred.all.forEach((p) => collectConditionFields(p, out));
  if (pred.any) pred.any.forEach((p) => collectConditionFields(p, out));
  if (pred.not) collectConditionFields(pred.not, out);
  if (pred.field) out.add(pred.field);
}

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

function computeLayoutAndHealth(tasks: any[], edges: { from: string; to: string }[]) {
  const codes = new Set<string>(tasks.map((t) => t.taskCode));
  const byCode = new Map<string, any>(tasks.map((t) => [t.taskCode, t]));
  const adj = new Map<string, string[]>();
  const rev = new Map<string, string[]>();
  const indeg = new Map<string, number>();

  for (const c of codes) {
    adj.set(c, []);
    rev.set(c, []);
    indeg.set(c, 0);
  }
  const validEdges: { from: string; to: string; idx: number }[] = [];
  const issues: HealthIssue[] = [];

  edges.forEach((e, idx) => {
    if (!codes.has(e.from) || !codes.has(e.to)) {
      issues.push({ severity: "error", message: `Edge ${e.from} → ${e.to} references a missing task.` });
      return;
    }
    if (e.from === e.to) {
      issues.push({ severity: "error", message: `Self-loop detected on ${e.from}.`, taskCode: e.from });
      return;
    }
    validEdges.push({ from: e.from, to: e.to, idx });
    adj.get(e.from)!.push(e.to);
    rev.get(e.to)!.push(e.from);
    indeg.set(e.to, (indeg.get(e.to) ?? 0) + 1);
  });

  // Topological order + longest-path stage assignment
  const depth = new Map<string, number>();
  const crit = new Map<string, number>();
  const queue: string[] = [];
  for (const [c, d] of indeg.entries()) {
    if (d === 0) {
      depth.set(c, 0);
      crit.set(c, Number(byCode.get(c)?.slaHours ?? 0));
      queue.push(c);
    }
  }
  const order: string[] = [];
  while (queue.length > 0) {
    const u = queue.shift()!;
    order.push(u);
    const uDepth = depth.get(u) ?? 0;
    const uCrit = crit.get(u) ?? 0;
    for (const v of adj.get(u) ?? []) {
      const vSla = Number(byCode.get(v)?.slaHours ?? 0);
      depth.set(v, Math.max(depth.get(v) ?? 0, uDepth + 1));
      crit.set(v, Math.max(crit.get(v) ?? 0, uCrit + vSla));
      const nd = (indeg.get(v) ?? 1) - 1;
      indeg.set(v, nd);
      if (nd === 0) queue.push(v);
    }
  }

  const cycleNodes = new Set<string>([...codes].filter((c) => !order.includes(c)));
  const hasCycle = cycleNodes.size > 0;
  if (hasCycle) {
    issues.push({ severity: "error", message: `Cycle detected involving: ${[...cycleNodes].join(", ")}. Remove cyclic edge(s) before publishing.` });
  }

  const maxDepth = Math.max(0, ...[...depth.values()]);
  const stages: any[][] = [];
  for (let i = 0; i <= maxDepth; i += 1) stages.push([]);
  for (const t of tasks) {
    if (cycleNodes.has(t.taskCode)) continue;
    const d = depth.get(t.taskCode) ?? 0;
    if (!stages[d]) stages[d] = [];
    stages[d].push(t);
  }
  const nonEmptyStages = stages.filter((s) => s.length > 0);
  if (cycleNodes.size > 0) {
    nonEmptyStages.push(tasks.filter((t) => cycleNodes.has(t.taskCode)));
  }

  // Ancestor map (for putting upstream tasks first in SoD picker)
  const roots = tasks.filter((t) => (rev.get(t.taskCode) ?? []).length === 0 && !cycleNodes.has(t.taskCode));
  if (tasks.length > 1 && roots.length > 1) {
    const disconnected = roots.filter((r) => (adj.get(r.taskCode) ?? []).length === 0);
    for (const d of disconnected) {
      issues.push({ severity: "warn", message: `${d.taskCode} is disconnected (no incoming or outgoing edges).`, taskCode: d.taskCode });
    }
  }

  for (const t of tasks) {
    if (t.taskType === "FOUR_EYES_APPROVAL" && (t.distinctFromTaskCodes ?? []).length === 0) {
      issues.push({ severity: "warn", message: `${t.taskCode} is Four-Eyes Approval with no SoD tasks selected.`, taskCode: t.taskCode });
    }
    if ((t.distinctFromTaskCodes ?? []).includes(t.taskCode)) {
      issues.push({ severity: "error", message: `${t.taskCode} cannot reference itself in Maker-Checker SoD.`, taskCode: t.taskCode });
    }
    if ((t.taskType === "DOC_VERIFICATION" || t.taskType === "CLIENT_DOC_COLLECTION") && (t.requiredDocumentTypes ?? []).length === 0) {
      issues.push({ severity: "warn", message: `${t.taskCode} has no required document type assigned.`, taskCode: t.taskCode });
    }
    if (t.onRejectReopenTaskCode && !codes.has(t.onRejectReopenTaskCode)) {
      issues.push({ severity: "error", message: `${t.taskCode} reopen target ${t.onRejectReopenTaskCode} does not exist.`, taskCode: t.taskCode });
    }
  }

  const criticalPathHours = hasCycle ? 0 : Math.max(0, ...[...crit.values()]);
  return { stages: nonEmptyStages, hasCycle, cycleNodes, validEdges, issues, criticalPathHours, rev };
}

function summarizeCondition(pred: AstPredicate | undefined): string {
  if (!pred) return "";
  if (pred.field && pred.op) {
    if (pred.op === "isEmpty" || pred.op === "notEmpty") return `${pred.field} ${pred.op}`;
    return `${pred.field} ${pred.op} ${formatRuleValue(pred.value)}`;
  }
  return "compound rule";
}

export const WorkflowBuilderStudio: React.FC<Props> = ({
  doc,
  readOnly,
  queues,
  documentTypes = [],
  activeFormSchema,
  onChange,
}) => {
  const [selectedCode, setSelectedCode] = useState<string | null>(doc.tasks?.[0]?.taskCode ?? null);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("step");
  const [selectedEdgeIdx, setSelectedEdgeIdx] = useState<number | null>(null);
  const [simOpen, setSimOpen] = useState(false);
  const [simValues, setSimValues] = useState<Record<string, any>>({});
  const [customDocInput, setCustomDocInput] = useState("");
  const [newEdgeForm, setNewEdgeForm] = useState({ from: "", to: "" });
  const [roleOptions, setRoleOptions] = useState<{ value: string; label: string }[]>([]);

  useEffect(() => {
    let active = true;
    apiFetch<{ items: { value: string; label: string }[] }>("/catalog/lookups/roles?limit=100")
      .then((res) => {
        if (active) setRoleOptions(res.items ?? []);
      })
      .catch(() => {
        if (active) setRoleOptions([]);
      });
    return () => {
      active = false;
    };
  }, []);

  // Drag-to-connect / click-to-connect state
  const [connectFrom, setConnectFrom] = useState<string | null>(null);
  const [pointerPos, setPointerPos] = useState<{ x: number; y: number } | null>(null);
  const [hoverTarget, setHoverTarget] = useState<string | null>(null);

  const canvasInnerRef = useRef<HTMLDivElement>(null);
  const nodeRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const [ports, setPorts] = useState<Map<string, PortCoords>>(new Map());
  const [svgSize, setSvgSize] = useState<{ w: number; h: number }>({ w: 800, h: 320 });

  const tasks: any[] = doc.tasks ?? [];
  const edges: { from: string; to: string }[] = doc.edges ?? [];

  const layout = useMemo(() => computeLayoutAndHealth(tasks, edges), [tasks, edges]);
  const selectedIdx = useMemo(
    () => (selectedCode ? tasks.findIndex((t) => t.taskCode === selectedCode) : -1),
    [tasks, selectedCode]
  );
  const selectedTask = selectedIdx >= 0 ? tasks[selectedIdx] : null;

  // Fields referenced in conditional activation rules (for Simulate Path bar)
  const simFields = useMemo(() => {
    const s = new Set<string>();
    for (const t of tasks) collectConditionFields(t.activationCondition, s);
    return [...s];
  }, [tasks]);

  // Seed default sim values for booleans/enums
  useEffect(() => {
    setSimValues((prev) => {
      const next = { ...prev };
      for (const fk of simFields) {
        if (fk in next) continue;
        const ff = activeFormSchema?.fields.find((x) => x.key === fk);
        if (ff?.dataType === "boolean") next[fk] = false;
        else if (ff?.options?.length) next[fk] = ff.options[0].value;
        else next[fk] = "";
      }
      return next;
    });
  }, [simFields, activeFormSchema]);

  const activeMap = useMemo(() => {
    const m = new Map<string, boolean>();
    for (const t of tasks) {
      if (!simOpen || !t.activationCondition) m.set(t.taskCode, true);
      else m.set(t.taskCode, evalPredicate(t.activationCondition, simValues));
    }
    return m;
  }, [tasks, simOpen, simValues]);

  // Measure port coordinates whenever tasks, edges, layout, or container size changes
  const measurePorts = useCallback(() => {
    const root = canvasInnerRef.current;
    if (!root) return;
    const base = root.getBoundingClientRect();
    const next = new Map<string, PortCoords>();
    for (const t of tasks) {
      const el = nodeRefs.current.get(t.taskCode);
      if (!el) continue;
      const r = el.getBoundingClientRect();
      next.set(t.taskCode, {
        inX: r.left - base.left,
        inY: r.top - base.top + r.height / 2,
        outX: r.right - base.left,
        outY: r.top - base.top + r.height / 2,
        bottomX: r.left - base.left + r.width / 2,
        bottomY: r.bottom - base.top,
      });
    }
    setPorts(next);
    setSvgSize({ w: Math.max(root.scrollWidth, base.width), h: Math.max(root.scrollHeight, base.height) });
  }, [tasks]);

  useLayoutEffect(() => {
    measurePorts();
    const id = window.requestAnimationFrame(measurePorts);
    return () => window.cancelAnimationFrame(id);
  }, [measurePorts, edges.length, simOpen, layout.stages.length]);

  useEffect(() => {
    const root = canvasInnerRef.current;
    if (!root || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measurePorts());
    ro.observe(root);
    window.addEventListener("resize", measurePorts);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", measurePorts);
    };
  }, [measurePorts]);

  // Pointer tracking for drag-to-connect rubber band
  useEffect(() => {
    if (!connectFrom) return;
    const onMove = (e: MouseEvent) => {
      const root = canvasInnerRef.current;
      if (!root) return;
      const base = root.getBoundingClientRect();
      setPointerPos({ x: e.clientX - base.left, y: e.clientY - base.top });
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setConnectFrom(null);
        setPointerPos(null);
        setHoverTarget(null);
      }
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("keydown", onKey);
    };
  }, [connectFrom]);

  // ---------------------------------------------------------------------------
  // Mutations
  // ---------------------------------------------------------------------------
  const addEdge = (from: string, to: string) => {
    if (readOnly || !from || !to || from === to) return;
    onChange((d) => {
      d.edges = d.edges ?? [];
      if (!d.edges.some((x: any) => x.from === from && x.to === to)) {
        d.edges.push({ from, to });
      }
    });
  };

  const removeEdge = (idx: number) => {
    if (readOnly) return;
    onChange((d) => {
      d.edges.splice(idx, 1);
    });
    setSelectedEdgeIdx(null);
  };

  const addTask = (taskType: string, customTitle?: string) => {
    if (readOnly) return;
    const existing = new Set<string>(tasks.map((t) => t.taskCode));
    const meta = TYPE_META[taskType] ?? TYPE_META.ACTION;
    const code = uniqueTaskCode(meta.short.replace(/\s+/g, "_"), existing);
    const linkFrom = selectedCode && existing.has(selectedCode) ? selectedCode : null;
    onChange((d) => {
      d.tasks.push({
        taskCode: code,
        title: customTitle || meta.label,
        taskType,
        queueBinding: { mode: "INHERIT_REQUEST_QUEUE" },
        requiredBeforeClosure: true,
        slaHours: taskType === "CLIENT_DOC_COLLECTION" ? 24 : 2,
        ...(taskType === "FOUR_EYES_APPROVAL" ? { minApproverRole: "OPS_CHECKER" } : {}),
        ...(taskType === "EXTERNAL_SYSTEM_UPDATE" ? { captureExternalRef: true } : {}),
      });
      if (linkFrom) {
        d.edges.push({ from: linkFrom, to: code });
      }
    });
    setSelectedCode(code);
    setInspectorTab("step");
  };

  const addPattern = (kind: "maker_checker" | "doc_gate") => {
    if (readOnly) return;
    const existing = new Set<string>(tasks.map((t) => t.taskCode));
    const linkFrom = selectedCode && existing.has(selectedCode) ? selectedCode : null;
    if (kind === "maker_checker") {
      const makerCode = uniqueTaskCode("MAKER_VERIFY", existing);
      existing.add(makerCode);
      const checkerCode = uniqueTaskCode("FOUR_EYES", existing);
      onChange((d) => {
        d.tasks.push(
          { taskCode: makerCode, title: "Verify Details & Evidence (Maker)", taskType: "DOC_VERIFICATION", queueBinding: { mode: "INHERIT_REQUEST_QUEUE" }, slaHours: 2, requiredBeforeClosure: true },
          { taskCode: checkerCode, title: "Four-Eyes Final Approval (Checker)", taskType: "FOUR_EYES_APPROVAL", queueBinding: { mode: "INHERIT_REQUEST_QUEUE" }, distinctFromTaskCodes: [makerCode], minApproverRole: "OPS_CHECKER", onRejectReopenTaskCode: makerCode, slaHours: 2, requiredBeforeClosure: true }
        );
        if (linkFrom) d.edges.push({ from: linkFrom, to: makerCode });
        d.edges.push({ from: makerCode, to: checkerCode });
      });
      setSelectedCode(checkerCode);
    } else {
      const docCode = uniqueTaskCode("CLIENT_DOC", existing);
      existing.add(docCode);
      const verCode = uniqueTaskCode("DOC_VERIFY", existing);
      const firstDoc = activeFormSchema?.documentRequirements?.[0]?.documentType;
      onChange((d) => {
        d.tasks.push(
          { taskCode: docCode, title: "Collect Client Document", taskType: "CLIENT_DOC_COLLECTION", queueBinding: { mode: "INHERIT_REQUEST_QUEUE" }, ...(firstDoc ? { requiredDocumentTypes: [firstDoc] } : {}), slaHours: 24, requiredBeforeClosure: true },
          { taskCode: verCode, title: "Verify Uploaded Document", taskType: "DOC_VERIFICATION", queueBinding: { mode: "INHERIT_REQUEST_QUEUE" }, ...(firstDoc ? { requiredDocumentTypes: [firstDoc] } : {}), onRejectReopenTaskCode: docCode, slaHours: 2, requiredBeforeClosure: true }
        );
        if (linkFrom) d.edges.push({ from: linkFrom, to: docCode });
        d.edges.push({ from: docCode, to: verCode });
      });
      setSelectedCode(verCode);
    }
    setInspectorTab("step");
  };

  const duplicateTask = (code: string) => {
    if (readOnly) return;
    const orig = tasks.find((t) => t.taskCode === code);
    if (!orig) return;
    const existing = new Set<string>(tasks.map((t) => t.taskCode));
    const nextCode = uniqueTaskCode("COPY", existing);
    onChange((d) => {
      const copy = structuredClone(orig);
      copy.taskCode = nextCode;
      copy.title = `${orig.title} (Copy)`;
      d.tasks.push(copy);
    });
    setSelectedCode(nextCode);
    setInspectorTab("step");
  };

  const deleteTask = (code: string) => {
    if (readOnly) return;
    onChange((d) => {
      d.tasks = d.tasks.filter((t: any) => t.taskCode !== code);
      d.edges = (d.edges ?? []).filter((e: any) => e.from !== code && e.to !== code);
      for (const t of d.tasks) {
        if (t.distinctFromTaskCodes) {
          const filtered = t.distinctFromTaskCodes.filter((x: string) => x !== code);
          if (filtered.length) t.distinctFromTaskCodes = filtered;
          else delete t.distinctFromTaskCodes;
        }
        if (t.onRejectReopenTaskCode === code) delete t.onRejectReopenTaskCode;
      }
    });
    if (selectedCode === code) setSelectedCode(tasks.find((t) => t.taskCode !== code)?.taskCode ?? null);
  };

  const renameTaskCode = (oldCode: string, rawNew: string) => {
    const newCode = rawNew.toUpperCase().replace(/[^A-Z0-9_]/g, "_");
    if (!newCode || newCode === oldCode) return;
    onChange((d) => {
      const t = d.tasks.find((x: any) => x.taskCode === oldCode);
      if (!t) return;
      t.taskCode = newCode;
      d.edges = (d.edges ?? []).map((e: any) => ({
        from: e.from === oldCode ? newCode : e.from,
        to: e.to === oldCode ? newCode : e.to,
      }));
      for (const item of d.tasks) {
        if (item.distinctFromTaskCodes) {
          item.distinctFromTaskCodes = item.distinctFromTaskCodes.map((c: string) => (c === oldCode ? newCode : c));
        }
        if (item.onRejectReopenTaskCode === oldCode) item.onRejectReopenTaskCode = newCode;
      }
    });
    setSelectedCode(newCode);
  };

  const toggleArrayItem = (field: "distinctFromTaskCodes" | "requiredDocumentTypes", value: string) => {
    if (readOnly || selectedIdx < 0) return;
    onChange((d) => {
      const cur: string[] = [...(d.tasks[selectedIdx][field] ?? [])];
      const next = cur.includes(value) ? cur.filter((x) => x !== value) : [...cur, value];
      if (next.length) d.tasks[selectedIdx][field] = next;
      else delete d.tasks[selectedIdx][field];
    });
  };

  // Document type options: active form schema + document-service registry + any already referenced on this task
  const availableDocTypes = useMemo(() => {
    const map = new Map<string, string>();
    for (const dr of activeFormSchema?.documentRequirements ?? []) {
      map.set(dr.documentType, dr.label);
    }
    for (const dt of documentTypes) {
      if (dt?.active !== false && dt?.code && !map.has(dt.code)) {
        map.set(dt.code, dt.label || dt.code);
      }
    }
    for (const dt of selectedTask?.requiredDocumentTypes ?? []) {
      if (!map.has(dt)) map.set(dt, dt);
    }
    return [...map.entries()].map(([value, label]) => ({ value, label }));
  }, [activeFormSchema, documentTypes, selectedTask]);

  const errorCount = layout.issues.filter((i) => i.severity === "error").length;
  const warnCount = layout.issues.filter((i) => i.severity === "warn").length;

  return (
    <div className="wf-studio">
      {/* LEFT: Task Step Palette & Quick Patterns */}
      <aside className="fb-palette">
        <div className="fb-pane-head">
          <span>Workflow Steps</span>
          {readOnly && <span className="badge badge-warn">Locked</span>}
        </div>
        <div className="fb-palette-body">
          {!readOnly && (
            <div className="muted" style={{ fontSize: 11, marginBottom: 8 }}>
              Drag or click to add{selectedCode ? ` (auto-links after ${selectedCode})` : ""}.
            </div>
          )}
          <div className="fb-palette-group">Task Types</div>
          <div className="fb-palette-list" style={{ marginBottom: 12 }}>
            {TASK_TYPES.map((tt) => {
              const meta = TYPE_META[tt];
              return (
                <button
                  key={tt}
                  type="button"
                  className={`fb-palette-item ${readOnly ? "disabled" : ""}`}
                  draggable={!readOnly}
                  disabled={readOnly}
                  onDragStart={(e) => {
                    e.dataTransfer.setData("application/x-srt-wf", tt);
                    e.dataTransfer.effectAllowed = "copy";
                  }}
                  onClick={() => addTask(tt)}
                >
                  <span className="fb-palette-icon" style={{ color: meta.color }}>{meta.icon}</span>
                  <span>{meta.label}</span>
                </button>
              );
            })}
          </div>

          <div className="fb-palette-group">Quick Patterns</div>
          <div className="fb-palette-list">
            <button
              type="button"
              className={`fb-palette-item ${readOnly ? "disabled" : ""}`}
              disabled={readOnly}
              onClick={() => addPattern("maker_checker")}
            >
              <span className="fb-palette-icon" style={{ color: "#b91c1c" }}><Sparkles size={13} /></span>
              <span>Maker → Checker Pair</span>
            </button>
            <button
              type="button"
              className={`fb-palette-item ${readOnly ? "disabled" : ""}`}
              disabled={readOnly}
              onClick={() => addPattern("doc_gate")}
            >
              <span className="fb-palette-icon" style={{ color: "#0f766e" }}><GitFork size={13} /></span>
              <span>Doc Collect → Verify</span>
            </button>
          </div>
        </div>
        <div className="fb-palette-foot muted" style={{ fontSize: 10.5 }}>
          Tip: Click or drag a step’s right <strong>●</strong> port onto another step’s left <strong>●</strong> port to wire edges.
        </div>
      </aside>

      {/* CENTER: Interactive SVG-Connected DAG Canvas */}
      <section className="wf-canvas-wrap">
        {/* Metrics + Simulate Path toolbar */}
        <div className="wf-toolbar">
          <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
            <span className="badge badge-info">{tasks.length} steps · {edges.length} edges</span>
            <span className="badge">Critical path: {layout.criticalPathHours}h</span>
            {errorCount > 0 ? (
              <button type="button" className="badge badge-err" style={{ border: "none", cursor: "pointer" }} onClick={() => setInspectorTab("health")}>
                <AlertTriangle size={11} /> {errorCount} error{errorCount > 1 ? "s" : ""}
              </button>
            ) : warnCount > 0 ? (
              <button type="button" className="badge badge-warn" style={{ border: "none", cursor: "pointer" }} onClick={() => setInspectorTab("health")}>
                <AlertTriangle size={11} /> {warnCount} warning{warnCount > 1 ? "s" : ""}
              </button>
            ) : (
              <button type="button" className="badge badge-ok" style={{ border: "none", cursor: "pointer" }} onClick={() => setInspectorTab("health")}>
                <CheckCircle2 size={11} /> Healthy DAG
              </button>
            )}
          </div>
          <div className="row" style={{ gap: 6 }}>
            {connectFrom && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setConnectFrom(null); setPointerPos(null); }}>
                <X size={12} /> Cancel link ({connectFrom})
              </button>
            )}
            {simFields.length > 0 && (
              <button type="button" className={`btn btn-sm ${simOpen ? "btn-primary" : "btn-ghost"}`} onClick={() => setSimOpen((v) => !v)}>
                <Play size={12} /> {simOpen ? "Simulating Path" : "Simulate Path"}
              </button>
            )}
          </div>
        </div>

        {/* Conditional Path Simulator Strip */}
        {simOpen && simFields.length > 0 && (
          <div className="wf-sim-bar">
            <span className="badge badge-info">Scenario</span>
            {simFields.map((fk) => {
              const ff = activeFormSchema?.fields.find((x) => x.key === fk);
              if (ff?.dataType === "boolean" || typeof simValues[fk] === "boolean") {
                return (
                  <label key={fk} className="row" style={{ fontSize: 12, background: "#fff", border: "1px solid var(--border)", borderRadius: 6, padding: "4px 8px" }}>
                    <input
                      type="checkbox"
                      checked={Boolean(simValues[fk])}
                      onChange={(e) => setSimValues((prev) => ({ ...prev, [fk]: e.target.checked }))}
                    />
                    <span className="mono">{fk}</span>
                  </label>
                );
              }
              if (ff?.options?.length) {
                return (
                  <div key={fk} className="row" style={{ gap: 5 }}>
                    <span className="mono muted" style={{ fontSize: 11.5 }}>{fk}:</span>
                    <select
                      className="input input-sm"
                      style={{ width: 150 }}
                      value={simValues[fk] ?? ""}
                      onChange={(e) => setSimValues((prev) => ({ ...prev, [fk]: e.target.value }))}
                    >
                      {ff.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  </div>
                );
              }
              return (
                <div key={fk} className="row" style={{ gap: 5 }}>
                  <span className="mono muted" style={{ fontSize: 11.5 }}>{fk}:</span>
                  <input
                    className="input input-sm"
                    style={{ width: 130 }}
                    value={simValues[fk] ?? ""}
                    onChange={(e) => setSimValues((prev) => ({ ...prev, [fk]: e.target.value }))}
                  />
                </div>
              );
            })}
            <span className="muted" style={{ fontSize: 11.5 }}>Dimmed tasks are skipped.</span>
          </div>
        )}

        {/* Scrollable Graph Stage */}
        <div
          className="wf-canvas-scroll"
          onDragOver={(e) => {
            if (!readOnly && e.dataTransfer.types.includes("application/x-srt-wf")) e.preventDefault();
          }}
          onDrop={(e) => {
            const tt = e.dataTransfer.getData("application/x-srt-wf");
            if (tt) {
              e.preventDefault();
              addTask(tt);
            }
          }}
          onClick={() => {
            setSelectedEdgeIdx(null);
            if (connectFrom) {
              setConnectFrom(null);
              setPointerPos(null);
            }
          }}
        >
          <div ref={canvasInnerRef} className="wf-canvas-inner">
            {/* Curved Bezier Edge Overlay */}
            <svg className="wf-svg" width={svgSize.w} height={svgSize.h}>
              <defs>
                <marker id="wf-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#52769c" />
                </marker>
                <marker id="wf-arrow-sel" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#0b66c3" />
                </marker>
                <marker id="wf-arrow-reject" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#dc2626" />
                </marker>
              </defs>

              {/* Forward Edges */}
              {layout.validEdges.map(({ from, to, idx }) => {
                const a = ports.get(from);
                const b = ports.get(to);
                if (!a || !b) return null;
                const isSel = selectedEdgeIdx === idx;
                const isSkipped = simOpen && (!activeMap.get(from) || !activeMap.get(to));
                const isBack = b.inX < a.outX - 10;
                const dx = isBack ? 90 : Math.max(46, Math.abs(b.inX - a.outX) * 0.5);
                const d = isBack
                  ? `M ${a.outX} ${a.outY} C ${a.outX + 60} ${a.outY - 75}, ${b.inX - 60} ${b.inY - 75}, ${b.inX} ${b.inY}`
                  : `M ${a.outX} ${a.outY} C ${a.outX + dx} ${a.outY}, ${b.inX - dx} ${b.inY}, ${b.inX} ${b.inY}`;
                const midX = (a.outX + b.inX) / 2;
                const midY = isBack ? Math.min(a.outY, b.inY) - 56 : (a.outY + b.inY) / 2;

                return (
                  <g key={`${from}-${to}-${idx}`}>
                    <path
                      d={d}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={14}
                      style={{ cursor: "pointer", pointerEvents: "stroke" }}
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelectedEdgeIdx(isSel ? null : idx);
                      }}
                    />
                    <path
                      d={d}
                      fill="none"
                      stroke={isSel ? "#0b66c3" : isBack ? "#dc2626" : isSkipped ? "#b8c4d3" : "#52769c"}
                      strokeWidth={isSel ? 2.8 : 2}
                      strokeDasharray={isSkipped || isBack ? "5 4" : undefined}
                      markerEnd={isSel ? "url(#wf-arrow-sel)" : isBack ? "url(#wf-arrow-reject)" : "url(#wf-arrow)"}
                    />
                    {isSel && !readOnly && (
                      <g
                        style={{ cursor: "pointer", pointerEvents: "all" }}
                        onClick={(e) => {
                          e.stopPropagation();
                          removeEdge(idx);
                        }}
                      >
                        <circle cx={midX} cy={midY} r={10} fill="#b91c1c" />
                        <text x={midX} y={midY + 3.5} textAnchor="middle" fill="#fff" fontSize={12} fontWeight={700}>×</text>
                      </g>
                    )}
                  </g>
                );
              })}

              {/* Reject -> Reopen Loop Arcs */}
              {tasks.map((t, idx) => {
                if (!t.onRejectReopenTaskCode) return null;
                const a = ports.get(t.taskCode);
                const b = ports.get(t.onRejectReopenTaskCode);
                if (!a || !b) return null;
                const dropY = Math.max(a.bottomY, b.bottomY) + 34 + (idx % 3) * 18;
                const d = `M ${a.bottomX} ${a.bottomY} C ${a.bottomX} ${dropY}, ${b.bottomX} ${dropY}, ${b.bottomX} ${b.bottomY}`;
                const lx = (a.bottomX + b.bottomX) / 2;
                const ly = dropY - 8;
                return (
                  <g key={`reopen-${t.taskCode}`}>
                    <path
                      d={d}
                      fill="none"
                      stroke="#dc2626"
                      strokeWidth={1.6}
                      strokeDasharray="5 4"
                      opacity={0.75}
                      markerEnd="url(#wf-arrow-reject)"
                    />
                    <rect x={lx - 26} y={ly - 9} width={52} height={15} rx={7} fill="#fef2f2" stroke="#fca5a5" strokeWidth={0.8} />
                    <text x={lx} y={ly + 1.5} textAnchor="middle" fill="#b91c1c" fontSize={9} fontWeight={700}>Reject ↺</text>
                  </g>
                );
              })}

              {/* Live Rubber-Band Wire While Connecting */}
              {connectFrom && pointerPos && ports.get(connectFrom) && (() => {
                const a = ports.get(connectFrom)!;
                const dx = Math.max(40, Math.abs(pointerPos.x - a.outX) * 0.45);
                return (
                  <path
                    d={`M ${a.outX} ${a.outY} C ${a.outX + dx} ${a.outY}, ${pointerPos.x - dx} ${pointerPos.y}, ${pointerPos.x} ${pointerPos.y}`}
                    fill="none"
                    stroke="#0b66c3"
                    strokeWidth={2.2}
                    strokeDasharray="5 4"
                  />
                );
              })()}
            </svg>

            {/* Stage Columns */}
            <div className="wf-stages">
              {layout.stages.map((stage, sIdx) => {
                const isCycleCol = stage.some((t: any) => layout.cycleNodes.has(t.taskCode));
                return (
                  <div key={sIdx} className="wf-stage-col">
                    <div className={`wf-stage-label ${isCycleCol ? "cycle" : ""}`}>
                      {isCycleCol ? "CYCLE DETECTED" : `STAGE ${sIdx + 1}`}
                    </div>
                    {stage.map((t: any) => {
                      const meta = TYPE_META[t.taskType] ?? TYPE_META.ACTION;
                      const isSel = selectedCode === t.taskCode;
                      const isSkipped = simOpen && activeMap.get(t.taskCode) === false;
                      const taskIssues = layout.issues.filter((i) => i.taskCode === t.taskCode);
                      const isTargetHover = hoverTarget === t.taskCode && connectFrom && connectFrom !== t.taskCode;

                      return (
                        <div
                          key={t.taskCode}
                          ref={(el) => {
                            if (el) nodeRefs.current.set(t.taskCode, el);
                            else nodeRefs.current.delete(t.taskCode);
                          }}
                          className={`wf-node ${isSel ? "selected" : ""} ${isSkipped ? "skipped" : ""} ${isTargetHover ? "connect-hover" : ""} ${layout.cycleNodes.has(t.taskCode) ? "cycle" : ""}`}
                          style={{ borderLeftColor: meta.color }}
                          onClick={(e) => {
                            e.stopPropagation();
                            if (connectFrom && connectFrom !== t.taskCode) {
                              addEdge(connectFrom, t.taskCode);
                              setConnectFrom(null);
                              setPointerPos(null);
                              setHoverTarget(null);
                              return;
                            }
                            setSelectedCode(t.taskCode);
                            setSelectedEdgeIdx(null);
                            setInspectorTab("step");
                          }}
                          onMouseEnter={() => { if (connectFrom) setHoverTarget(t.taskCode); }}
                          onMouseLeave={() => { if (hoverTarget === t.taskCode) setHoverTarget(null); }}
                          onMouseUp={() => {
                            if (connectFrom && connectFrom !== t.taskCode) {
                              addEdge(connectFrom, t.taskCode);
                              setConnectFrom(null);
                              setPointerPos(null);
                              setHoverTarget(null);
                            }
                          }}
                        >
                          {/* Input port */}
                          <button
                            type="button"
                            className={`wf-port wf-port-in ${connectFrom && connectFrom !== t.taskCode ? "ready" : ""}`}
                            title="Drop or click to connect incoming dependency"
                            disabled={readOnly}
                            onClick={(e) => {
                              e.stopPropagation();
                              if (connectFrom && connectFrom !== t.taskCode) {
                                addEdge(connectFrom, t.taskCode);
                                setConnectFrom(null);
                                setPointerPos(null);
                              }
                            }}
                          />
                          {/* Output port */}
                          {!readOnly && (
                            <button
                              type="button"
                              className={`wf-port wf-port-out ${connectFrom === t.taskCode ? "active" : ""}`}
                              title="Click or drag to connect to a downstream step"
                              onMouseDown={(e) => {
                                e.stopPropagation();
                                setConnectFrom(t.taskCode);
                                const root = canvasInnerRef.current;
                                if (root) {
                                  const base = root.getBoundingClientRect();
                                  setPointerPos({ x: e.clientX - base.left, y: e.clientY - base.top });
                                }
                              }}
                              onClick={(e) => e.stopPropagation()}
                            />
                          )}

                          <div className="row-between" style={{ gap: 4, marginBottom: 3 }}>
                            <span className="row" style={{ gap: 4, color: meta.color, fontSize: 10.5, fontWeight: 700 }}>
                              {meta.icon} {meta.short}
                            </span>
                            <div className="row" style={{ gap: 3 }}>
                              {t.slaHours && <span className="fb-chip fb-chip-info">{t.slaHours}h</span>}
                              {taskIssues.length > 0 && (
                                <span
                                  className="fb-chip fb-chip-warn"
                                  title={taskIssues.map((i) => i.message).join("\n")}
                                >
                                  <AlertTriangle size={9} />
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="mono" style={{ fontSize: 10.5, color: "var(--muted)" }}>{t.taskCode}</div>
                          <div className="wf-node-title">{t.title}</div>
                          <div className="row" style={{ flexWrap: "wrap", gap: 3, marginTop: 6 }}>
                            {isSkipped && <span className="fb-chip">SKIPPED</span>}
                            {(t.distinctFromTaskCodes ?? []).length > 0 && (
                              <span className="fb-chip" style={{ background: "#fee2e2", color: "#991b1b" }}>
                                SoD ×{t.distinctFromTaskCodes.length}
                              </span>
                            )}
                            {(t.requiredDocumentTypes ?? []).length > 0 && (
                              <span className="fb-chip fb-chip-warn">
                                Doc: {t.requiredDocumentTypes.length}
                              </span>
                            )}
                            {t.activationCondition && (
                              <span className="fb-chip" title={summarizeCondition(t.activationCondition)}>
                                IF {summarizeCondition(t.activationCondition).slice(0, 18)}
                              </span>
                            )}
                            {t.queueBinding?.mode === "FIXED_QUEUE_CODE" && t.queueBinding?.queueCode && (
                              <span className="fb-chip mono">{t.queueBinding.queueCode}</span>
                            )}
                            {t.onRejectReopenTaskCode && (
                              <span className="fb-chip" style={{ background: "#fef2f2", color: "#b91c1c" }}>
                                <RotateCcw size={9} /> {t.onRejectReopenTaskCode}
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        <div className="wf-canvas-hint">
          {selectedEdgeIdx !== null && edges[selectedEdgeIdx] ? (
            <div className="row-between">
              <span>Selected edge: <strong className="mono">{edges[selectedEdgeIdx].from} → {edges[selectedEdgeIdx].to}</strong></span>
              {!readOnly && (
                <button type="button" className="btn btn-danger btn-sm" onClick={() => removeEdge(selectedEdgeIdx)}>
                  <Trash2 size={12} /> Remove Edge
                </button>
              )}
            </div>
          ) : (
            <span className="muted">Click any step to edit its settings · Click any arrow to highlight &amp; delete · Dashed red arcs show Reject → Reopen loops.</span>
          )}
        </div>
      </section>

      {/* RIGHT: Step Settings & Health / Edges Side Panel */}
      <aside className="fb-inspector">
        <div className="fb-inspector-tabs" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <button type="button" className={`fb-itab ${inspectorTab === "step" ? "active" : ""}`} onClick={() => setInspectorTab("step")}>
            <SlidersHorizontal size={12} /> Step Settings
          </button>
          <button type="button" className={`fb-itab ${inspectorTab === "health" ? "active" : ""}`} onClick={() => setInspectorTab("health")}>
            <Activity size={12} /> Health ({layout.issues.length})
          </button>
        </div>

        <div className="fb-inspector-body">
          {inspectorTab === "step" && selectedTask && (
            <div className="fb-prop-stack">
              <div className="row-between">
                <span className="badge badge-info" style={{ background: `${(TYPE_META[selectedTask.taskType]?.color ?? "#0b66c3")}18`, color: TYPE_META[selectedTask.taskType]?.color ?? "#0b66c3" }}>
                  {TYPE_META[selectedTask.taskType]?.label ?? selectedTask.taskType}
                </span>
                {!readOnly && (
                  <div className="row" style={{ gap: 4 }}>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => duplicateTask(selectedTask.taskCode)} title="Duplicate"><Copy size={12} /></button>
                    <button type="button" className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => deleteTask(selectedTask.taskCode)} title="Delete"><Trash2 size={12} /></button>
                  </div>
                )}
              </div>

              <div>
                <label className="field-label">Step Title</label>
                <input className="input input-sm" disabled={readOnly} value={selectedTask.title ?? ""} onChange={(e) => onChange((d) => { d.tasks[selectedIdx].title = e.target.value; })} />
              </div>

              <div className="form-grid cols-2">
                <div>
                  <label className="field-label">Task Code</label>
                  <input className="input input-sm mono" disabled={readOnly} value={selectedTask.taskCode} onChange={(e) => renameTaskCode(selectedTask.taskCode, e.target.value)} />
                </div>
                <div>
                  <label className="field-label">SLA Hours</label>
                  <input className="input input-sm" type="number" step="0.5" min={0.25} disabled={readOnly} value={selectedTask.slaHours ?? 2} onChange={(e) => onChange((d) => { d.tasks[selectedIdx].slaHours = Number(e.target.value); })} />
                </div>
              </div>

              <div>
                <label className="field-label">Task Type</label>
                <select className="input input-sm" disabled={readOnly} value={selectedTask.taskType} onChange={(e) => onChange((d) => { d.tasks[selectedIdx].taskType = e.target.value; })}>
                  {TASK_TYPES.map((tt) => <option key={tt} value={tt}>{TYPE_META[tt].label} ({tt})</option>)}
                </select>
              </div>

              {/* Queue Binding */}
              <div className="fb-prop-group">
                <div className="fb-palette-group">Queue &amp; Completion</div>
                <select
                  className="input input-sm"
                  style={{ marginBottom: 6 }}
                  disabled={readOnly}
                  value={selectedTask.queueBinding?.mode ?? "INHERIT_REQUEST_QUEUE"}
                  onChange={(e) => onChange((d) => {
                    const mode = e.target.value;
                    d.tasks[selectedIdx].queueBinding = mode === "FIXED_QUEUE_CODE"
                      ? { mode, queueCode: queues[0]?.code ?? "" }
                      : { mode };
                  })}
                >
                  <option value="INHERIT_REQUEST_QUEUE">Inherit Request Queue</option>
                  <option value="FIXED_QUEUE_CODE">Route to Fixed Queue</option>
                </select>
                {selectedTask.queueBinding?.mode === "FIXED_QUEUE_CODE" && (
                  <select
                    className="input input-sm mono"
                    style={{ marginBottom: 6 }}
                    disabled={readOnly}
                    value={selectedTask.queueBinding?.queueCode ?? ""}
                    onChange={(e) => onChange((d) => { d.tasks[selectedIdx].queueBinding.queueCode = e.target.value; })}
                  >
                    {queues.map((q) => <option key={q.id} value={q.code}>{q.code} — {q.name}</option>)}
                  </select>
                )}
                <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
                  <label className="row" style={{ fontSize: 11.5 }}>
                    <input type="checkbox" disabled={readOnly} checked={selectedTask.requiredBeforeClosure !== false} onChange={(e) => onChange((d) => { d.tasks[selectedIdx].requiredBeforeClosure = e.target.checked; })} />
                    Required to close
                  </label>
                  <label className="row" style={{ fontSize: 11.5 }}>
                    <input type="checkbox" disabled={readOnly} checked={Boolean(selectedTask.captureExternalRef)} onChange={(e) => onChange((d) => { d.tasks[selectedIdx].captureExternalRef = e.target.checked; })} />
                    Capture ext. ref
                  </label>
                </div>
              </div>

              {/* Maker-Checker SoD Checkboxes */}
              <div className="fb-prop-group">
                <div className="row-between" style={{ marginBottom: 4 }}>
                  <span className="fb-palette-group" style={{ margin: 0 }}>Maker-Checker SoD</span>
                  {selectedTask.taskType === "FOUR_EYES_APPROVAL" && (selectedTask.distinctFromTaskCodes ?? []).length === 0 && (
                    <span className="fb-chip fb-chip-warn">Recommended</span>
                  )}
                </div>
                <div style={{ marginBottom: 6 }}>
                  <label className="field-label">Min Approver Role</label>
                  <select className="input input-sm" disabled={readOnly} value={selectedTask.minApproverRole ?? ""} onChange={(e) => onChange((d) => {
                    if (e.target.value) d.tasks[selectedIdx].minApproverRole = e.target.value;
                    else delete d.tasks[selectedIdx].minApproverRole;
                  })}>
                    <option value="">(Any queue member)</option>
                    {roleOptions.map((r) => (
                      <option key={r.value} value={r.value}>{r.label}</option>
                    ))}
                    {selectedTask.minApproverRole && !roleOptions.some((r) => r.value === selectedTask.minApproverRole) && (
                      <option value={selectedTask.minApproverRole}>{selectedTask.minApproverRole}</option>
                    )}
                  </select>
                </div>
                <div className="muted" style={{ fontSize: 11, marginBottom: 4 }}>Completer must differ from:</div>
                <div className="wf-checklist">
                  {tasks.filter((x) => x.taskCode !== selectedTask.taskCode).map((x) => {
                    const checked = (selectedTask.distinctFromTaskCodes ?? []).includes(x.taskCode);
                    return (
                      <label key={x.taskCode} className="wf-check-row">
                        <input
                          type="checkbox"
                          disabled={readOnly}
                          checked={checked}
                          onChange={() => toggleArrayItem("distinctFromTaskCodes", x.taskCode)}
                        />
                        <span className="mono">{x.taskCode}</span>
                        <span className="muted" style={{ fontSize: 10.5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{x.title}</span>
                      </label>
                    );
                  })}
                  {tasks.length <= 1 && <div className="muted" style={{ fontSize: 11 }}>Add another step to configure SoD.</div>}
                </div>
              </div>

              {/* Required Documents Multi-select */}
              <div className="fb-prop-group">
                <div className="fb-palette-group">Required Documents</div>
                {availableDocTypes.length > 0 && (
                  <div className="wf-checklist" style={{ marginBottom: 6 }}>
                    {availableDocTypes.map((dt) => (
                      <label key={dt.value} className="wf-check-row">
                        <input
                          type="checkbox"
                          disabled={readOnly}
                          checked={(selectedTask.requiredDocumentTypes ?? []).includes(dt.value)}
                          onChange={() => toggleArrayItem("requiredDocumentTypes", dt.value)}
                        />
                        <span className="mono">{dt.value}</span>
                      </label>
                    ))}
                  </div>
                )}
                {!readOnly && (
                  <div className="row" style={{ gap: 4 }}>
                    <input
                      className="input input-sm mono"
                      placeholder="CUSTOM_DOC_TYPE"
                      value={customDocInput}
                      onChange={(e) => setCustomDocInput(e.target.value.toUpperCase())}
                    />
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={!customDocInput.trim()}
                      onClick={() => {
                        const v = customDocInput.trim().toUpperCase();
                        if (!(selectedTask.requiredDocumentTypes ?? []).includes(v)) {
                          toggleArrayItem("requiredDocumentTypes", v);
                        }
                        setCustomDocInput("");
                      }}
                    >
                      <Plus size={11} />
                    </button>
                  </div>
                )}
              </div>

              {/* Activation Condition */}
              <div className="fb-prop-group">
                <div className="row-between" style={{ marginBottom: 4 }}>
                  <span className="fb-palette-group" style={{ margin: 0 }}>Conditional Execution</span>
                  <label className="row" style={{ fontSize: 11 }}>
                    <input
                      type="checkbox"
                      disabled={readOnly}
                      checked={Boolean(selectedTask.activationCondition)}
                      onChange={(e) => onChange((d) => {
                        if (e.target.checked) {
                          const firstField = activeFormSchema?.fields[0];
                          const defaultVal = firstField?.dataType === "boolean" ? true : firstField?.options?.[0]?.value ?? "";
                          d.tasks[selectedIdx].activationCondition = { field: firstField?.key ?? "beneficiary_changed", op: "eq", value: defaultVal };
                        } else {
                          delete d.tasks[selectedIdx].activationCondition;
                        }
                      })}
                    />
                    Conditional
                  </label>
                </div>
                {selectedTask.activationCondition ? (() => {
                  const cond = selectedTask.activationCondition;
                  if (!cond.field) {
                    return <div className="muted" style={{ fontSize: 11 }}>Compound condition — edit in JSON tab.</div>;
                  }
                  const condField = activeFormSchema?.fields.find((f) => f.key === cond.field);
                  const noVal = cond.op === "isEmpty" || cond.op === "notEmpty";
                  const isMulti = cond.op === "in" || cond.op === "notIn";
                  const isEqOp = cond.op === "eq" || cond.op === "neq";
                  const hasOptions = Boolean(condField?.options?.length);
                  const isBool = condField?.dataType === "boolean";
                  return (
                    <>
                      <select
                        className="input input-sm mono"
                        style={{ marginBottom: 4 }}
                        disabled={readOnly}
                        value={cond.field}
                        onChange={(e) => onChange((d) => {
                          const nextKey = e.target.value;
                          const nf = activeFormSchema?.fields.find((f) => f.key === nextKey);
                          const nextCond = d.tasks[selectedIdx].activationCondition;
                          nextCond.field = nextKey;
                          if (nf?.dataType === "boolean") {
                            nextCond.op = "eq";
                            nextCond.value = true;
                          } else if (nf?.options?.length) {
                            nextCond.value = nextCond.op === "in" || nextCond.op === "notIn" ? [nf.options[0].value] : nf.options[0].value;
                          } else if (typeof nextCond.value === "boolean") {
                            nextCond.value = "";
                          }
                        })}
                      >
                        {(activeFormSchema?.fields ?? []).map((f) => (
                          <option key={f.key} value={f.key}>{f.key} ({f.label})</option>
                        ))}
                        {!activeFormSchema?.fields.some((f) => f.key === cond.field) && (
                          <option value={cond.field}>{cond.field}</option>
                        )}
                      </select>
                      <div className="row" style={{ gap: 4 }}>
                        <select
                          className="input input-sm"
                          style={{ width: 92, flexShrink: 0 }}
                          disabled={readOnly}
                          value={cond.op}
                          onChange={(e) => onChange((d) => {
                            const nextOp = e.target.value;
                            const nextCond = d.tasks[selectedIdx].activationCondition;
                            nextCond.op = nextOp;
                            if (nextOp === "isEmpty" || nextOp === "notEmpty") {
                              delete nextCond.value;
                            } else if ((nextOp === "in" || nextOp === "notIn") && !Array.isArray(nextCond.value)) {
                              nextCond.value = nextCond.value !== undefined && nextCond.value !== "" ? [nextCond.value] : [];
                            } else if (!(nextOp === "in" || nextOp === "notIn") && Array.isArray(nextCond.value)) {
                              nextCond.value = nextCond.value[0] ?? "";
                            }
                          })}
                        >
                          {AST_OPS.map((op) => <option key={op} value={op}>{op}</option>)}
                        </select>
                        {noVal && <span className="muted" style={{ fontSize: 11 }}>(no value needed)</span>}
                        {!noVal && isEqOp && isBool && (
                          <select
                            className="input input-sm"
                            disabled={readOnly}
                            value={String(Boolean(cond.value))}
                            onChange={(e) => onChange((d) => { d.tasks[selectedIdx].activationCondition.value = e.target.value === "true"; })}
                          >
                            <option value="true">true</option>
                            <option value="false">false</option>
                          </select>
                        )}
                        {!noVal && isEqOp && !isBool && hasOptions && (
                          <select
                            className="input input-sm"
                            disabled={readOnly}
                            value={String(cond.value ?? "")}
                            onChange={(e) => onChange((d) => { d.tasks[selectedIdx].activationCondition.value = e.target.value; })}
                          >
                            {!condField!.options!.some((o) => o.value === String(cond.value ?? "")) && cond.value !== undefined && cond.value !== "" && (
                              <option value={String(cond.value)}>{String(cond.value)} (unmatched)</option>
                            )}
                            {condField!.options!.map((o) => (
                              <option key={o.value} value={o.value}>{o.label} ({o.value})</option>
                            ))}
                          </select>
                        )}
                        {!noVal && !(isEqOp && (isBool || hasOptions)) && !(isMulti && hasOptions) && (
                          <input
                            className="input input-sm"
                            disabled={readOnly}
                            placeholder={isMulti ? "VALUE1, VALUE2" : "Value"}
                            value={formatRuleValue(cond.value)}
                            onChange={(e) => onChange((d) => { d.tasks[selectedIdx].activationCondition.value = parseRuleValue(d.tasks[selectedIdx].activationCondition.op, e.target.value); })}
                          />
                        )}
                      </div>
                      {!noVal && isMulti && hasOptions && (
                        <div className="wf-checklist" style={{ marginTop: 6 }}>
                          {condField!.options!.map((o) => {
                            const selectedVals: string[] = Array.isArray(cond.value) ? cond.value.map(String) : [];
                            const checked = selectedVals.includes(o.value);
                            return (
                              <label key={o.value} className="wf-check-row">
                                <input
                                  type="checkbox"
                                  disabled={readOnly}
                                  checked={checked}
                                  onChange={() => onChange((d) => {
                                    const cur: string[] = Array.isArray(d.tasks[selectedIdx].activationCondition.value)
                                      ? d.tasks[selectedIdx].activationCondition.value.map(String)
                                      : [];
                                    d.tasks[selectedIdx].activationCondition.value = checked
                                      ? cur.filter((x) => x !== o.value)
                                      : [...cur, o.value];
                                  })}
                                />
                                <span>{o.label}</span>
                                <span className="mono muted" style={{ fontSize: 10.5 }}>({o.value})</span>
                              </label>
                            );
                          })}
                        </div>
                      )}
                    </>
                  );
                })() : (
                  <div className="muted" style={{ fontSize: 11 }}>Always runs when upstream tasks finish.</div>
                )}
              </div>

              {/* Reject -> Reopen Loop */}
              <div className="fb-prop-group">
                <div className="fb-palette-group">On Reject → Reopen Step</div>
                <select
                  className="input input-sm mono"
                  disabled={readOnly}
                  value={selectedTask.onRejectReopenTaskCode ?? ""}
                  onChange={(e) => onChange((d) => {
                    if (e.target.value) d.tasks[selectedIdx].onRejectReopenTaskCode = e.target.value;
                    else delete d.tasks[selectedIdx].onRejectReopenTaskCode;
                  })}
                >
                  <option value="">(None — no rework loop)</option>
                  {tasks.filter((x) => x.taskCode !== selectedTask.taskCode).map((x) => (
                    <option key={x.taskCode} value={x.taskCode}>{x.taskCode} — {x.title}</option>
                  ))}
                </select>
              </div>
            </div>
          )}

          {inspectorTab === "step" && !selectedTask && (
            <div className="muted center" style={{ padding: 24, fontSize: 12 }}>
              Click any step on the DAG canvas to configure its settings, SoD rules, doc gates, and conditional trigger.
            </div>
          )}

          {inspectorTab === "health" && (
            <div className="fb-prop-stack">
              <div className="fb-prop-group">
                <div className="fb-palette-group">Pre-Publish Validation</div>
                {layout.issues.length === 0 ? (
                  <div className="row" style={{ color: "var(--ok-text)", fontSize: 12 }}>
                    <CheckCircle2 size={14} /> Ready to publish! Acyclic DAG, no warnings.
                  </div>
                ) : (
                  layout.issues.map((issue, idx) => (
                    <div
                      key={idx}
                      className={`wf-issue ${issue.severity}`}
                      onClick={() => {
                        if (issue.taskCode) {
                          setSelectedCode(issue.taskCode);
                          setInspectorTab("step");
                        }
                      }}
                    >
                      <AlertTriangle size={12} style={{ flexShrink: 0, marginTop: 2 }} />
                      <span>{issue.message}</span>
                    </div>
                  ))
                )}
              </div>

              <div className="fb-prop-group">
                <div className="fb-palette-group">Connections / Edges ({edges.length})</div>
                {!readOnly && (
                  <div style={{ marginBottom: 8 }}>
                    <div className="row" style={{ gap: 4, marginBottom: 4 }}>
                      <select className="input input-sm mono" value={newEdgeForm.from} onChange={(e) => setNewEdgeForm({ ...newEdgeForm, from: e.target.value })}>
                        <option value="">From…</option>
                        {tasks.map((t) => <option key={t.taskCode} value={t.taskCode}>{t.taskCode}</option>)}
                      </select>
                      <select className="input input-sm mono" value={newEdgeForm.to} onChange={(e) => setNewEdgeForm({ ...newEdgeForm, to: e.target.value })}>
                        <option value="">To…</option>
                        {tasks.map((t) => <option key={t.taskCode} value={t.taskCode}>{t.taskCode}</option>)}
                      </select>
                    </div>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ width: "100%", justifyContent: "center" }}
                      disabled={!newEdgeForm.from || !newEdgeForm.to || newEdgeForm.from === newEdgeForm.to}
                      onClick={() => {
                        addEdge(newEdgeForm.from, newEdgeForm.to);
                        setNewEdgeForm({ from: "", to: "" });
                      }}
                    >
                      <Link2 size={12} /> Connect Edge
                    </button>
                  </div>
                )}
                <div className="wf-checklist">
                  {edges.map((ed, idx) => (
                    <div key={`${ed.from}-${ed.to}-${idx}`} className="row-between" style={{ padding: "3px 4px", fontSize: 11 }}>
                      <span className="mono">{ed.from} → {ed.to}</span>
                      {!readOnly && (
                        <button type="button" className="icon-btn" style={{ padding: 2 }} onClick={() => removeEdge(idx)}><Trash2 size={11} /></button>
                      )}
                    </div>
                  ))}
                  {edges.length === 0 && <div className="muted" style={{ fontSize: 11 }}>No edges yet.</div>}
                </div>
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
};
