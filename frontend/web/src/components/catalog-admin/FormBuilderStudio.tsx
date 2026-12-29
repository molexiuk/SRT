import React, { useMemo, useState } from "react";
import {
  AlignLeft,
  ArrowDown,
  ArrowUp,
  Building2,
  Calendar,
  CheckSquare,
  ChevronDown,
  CircleDot,
  Copy,
  Database,
  DollarSign,
  FileText,
  GripVertical,
  Hash,
  Info,
  List,
  Lock,
  Plus,
  Search,
  Settings2,
  Shield,
  SlidersHorizontal,
  Table2,
  Trash2,
  Type,
  User,
  Zap,
} from "lucide-react";
import { FormFieldDef } from "../dynamic-form/astEval";

interface Props {
  doc: any;
  readOnly: boolean;
  documentTypes?: any[];
  onChange: (mutator: (draft: any) => void) => void;
}

type InspectorTab = "props" | "rules" | "docs";

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  icon: React.ReactNode;
  defaults: Partial<FormFieldDef> & { promotedColumn?: string };
}

const PALETTE_ITEMS: PaletteItem[] = [
  { id: "text", group: "Inputs", label: "Text Input", icon: <Type size={13} />, defaults: { label: "Text Field", dataType: "string", componentType: "text", placeholder: "Enter value…" } },
  { id: "textarea", group: "Inputs", label: "Text Area", icon: <AlignLeft size={13} />, defaults: { label: "Notes / Details", dataType: "string", componentType: "textarea", colSpan: 2, placeholder: "Provide details…" } },
  { id: "number", group: "Inputs", label: "Number", icon: <Hash size={13} />, defaults: { label: "Quantity", dataType: "decimal", componentType: "number" } },
  { id: "currency_amount", group: "Inputs", label: "Currency Amount", icon: <DollarSign size={13} />, defaults: { label: "Notional Amount", dataType: "currency_amount", componentType: "currency_amount", placeholder: "0.00" } },
  { id: "checkbox", group: "Inputs", label: "Checkbox", icon: <CheckSquare size={13} />, defaults: { label: "Confirmation Flag", dataType: "boolean", componentType: "checkbox", defaultValue: false } },
  { id: "radio", group: "Inputs", label: "Radio Group", icon: <CircleDot size={13} />, defaults: { label: "Choice", dataType: "enum", componentType: "radio", options: [{ value: "OPT_A", label: "Option A" }, { value: "OPT_B", label: "Option B" }] } },

  { id: "select", group: "Selection", label: "Dropdown", icon: <ChevronDown size={13} />, defaults: { label: "Dropdown Select", dataType: "enum", componentType: "select", options: [{ value: "VAL_1", label: "Option 1" }, { value: "VAL_2", label: "Option 2" }] } },
  { id: "multi_select", group: "Selection", label: "Multi-Select", icon: <List size={13} />, defaults: { label: "Multi-Select", dataType: "multi_enum", componentType: "multi_select", options: [{ value: "VAL_1", label: "Option 1" }, { value: "VAL_2", label: "Option 2" }] } },

  { id: "date", group: "Dates & IDs", label: "Date", icon: <Calendar size={13} />, defaults: { label: "Date", dataType: "date", componentType: "date" } },
  { id: "settlement_date", group: "Dates & IDs", label: "Settlement Date", icon: <Calendar size={13} />, defaults: { label: "Settlement Date", dataType: "date", componentType: "settlement_date", validation: { calendarWarningCode: "TARGET2" } } },
  { id: "security_id", group: "Dates & IDs", label: "ISIN / CUSIP", icon: <Shield size={13} />, defaults: { label: "Security ID (ISIN)", dataType: "string", componentType: "security_id", promotedColumn: "isin", placeholder: "US0378331005" } },
  { id: "bic_swift", group: "Dates & IDs", label: "BIC / SWIFT", icon: <Building2 size={13} />, defaults: { label: "BIC / SWIFT Code", dataType: "string", componentType: "bic_swift", placeholder: "CITIUS33XXX", validation: { pattern: "^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$" } } },

  { id: "account_lookup", group: "SRT Lookups", label: "Counterparty / Account", icon: <Search size={13} />, defaults: { label: "Counterparty / Account", dataType: "entity_lookup", componentType: "account_lookup", required: true, promotedColumn: "account_code", helpText: "Search counterparty, LEI, MDM ID, account code, or ALERT ID.", lookupSource: { sourceKey: "accounts", searchable: true, autoFill: { counterparty_id: "customerCode" } } } },
  { id: "entity_lookup", group: "SRT Lookups", label: "Entity / Product Lookup", icon: <Database size={13} />, defaults: { label: "Lookup Field", dataType: "entity_lookup", componentType: "entity_lookup", lookupSource: { sourceKey: "products", searchable: true } } },
  { id: "user_lookup", group: "SRT Lookups", label: "User Lookup", icon: <User size={13} />, defaults: { label: "Assigned User", dataType: "user_lookup", componentType: "user_lookup" } },

  { id: "repeatable_grid", group: "Layout & Data", label: "Repeatable Grid", icon: <Table2 size={13} />, defaults: { label: "Line Items Grid", dataType: "repeatable_grid", componentType: "repeatable_grid", colSpan: 3, gridColumns: [{ key: "code", label: "Code", dataType: "string", componentType: "text", required: true }, { key: "description", label: "Description", dataType: "string", componentType: "text" }] } },
  { id: "info_callout", group: "Layout & Data", label: "Info Callout", icon: <Info size={13} />, defaults: { label: "Important Guidance", helpText: "Add instructions or compliance notes for submitters.", dataType: "string", componentType: "info_callout", colSpan: 3 } },
];

const DATA_TYPES = ["string", "integer", "decimal", "currency_amount", "date", "datetime", "boolean", "enum", "multi_enum", "entity_lookup", "user_lookup", "repeatable_grid"];
const COMPONENT_TYPES = ["text", "textarea", "number", "currency_amount", "security_id", "bic_swift", "date", "settlement_date", "datetime", "select", "multi_select", "checkbox", "radio", "entity_lookup", "account_lookup", "user_lookup", "repeatable_grid", "info_callout"];
const PROMOTED_COLS = ["", "counterparty_id", "account_code", "trade_id", "isin", "cusip", "settlement_date", "value_date", "currency", "notional_amount", "settlement_venue", "ccp_venue", "region_code"];
const LOOKUP_SOURCES = ["", "accounts", "counterparties", "customers", "individuals", "products", "legal_entities"];
const AST_OPS = ["eq", "neq", "in", "notIn", "gt", "gte", "lt", "lte", "isEmpty", "notEmpty", "matches"];
const RULE_ACTIONS = ["show", "hide", "require", "unrequire", "enable", "disable", "clearValue", "showWarningBanner", "addBarrierTag"];

type DragPayload =
  | { kind: "palette"; paletteId: string }
  | { kind: "field"; fieldKey: string; fromSectionId: string };

function uniqueKey(base: string, existing: Set<string>): string {
  const clean = base.toLowerCase().replace(/[^a-z0-9_]/g, "_").replace(/^[^a-z]+/, "f_") || "field";
  if (!existing.has(clean)) return clean;
  let i = 2;
  while (existing.has(`${clean}_${i}`)) i += 1;
  return `${clean}_${i}`;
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

function renderFieldMock(f: FormFieldDef & { promotedColumn?: string }) {
  if (f.componentType === "info_callout") {
    return (
      <div className="banner banner-info" style={{ margin: 0, fontSize: 11.5 }}>
        <Info size={13} /> <span>{f.helpText || f.label}</span>
      </div>
    );
  }
  if (f.componentType === "checkbox") {
    return (
      <div className="row" style={{ gap: 7, paddingTop: 4, fontSize: 12 }}>
        <input type="checkbox" disabled checked={Boolean(f.defaultValue)} readOnly />
        <span>{f.label}</span>
      </div>
    );
  }
  if (f.componentType === "textarea") {
    return <textarea className="input input-sm" rows={2} disabled placeholder={f.placeholder || "Multi-line text…"} readOnly />;
  }
  if (f.componentType === "radio") {
    return (
      <div className="row" style={{ flexWrap: "wrap", gap: 10, paddingTop: 3 }}>
        {(f.options ?? [{ value: "A", label: "Option A" }]).slice(0, 4).map((o) => (
          <label key={o.value} className="row muted" style={{ fontSize: 11.5, gap: 4 }}>
            <input type="radio" disabled readOnly /> {o.label}
          </label>
        ))}
      </div>
    );
  }
  if (f.componentType === "select" || f.componentType === "multi_select") {
    return (
      <select className="input input-sm" disabled>
        <option>{f.options?.[0]?.label ?? "Select option…"}</option>
      </select>
    );
  }
  if (f.componentType === "account_lookup") {
    return (
      <div className="combobox-input-wrap">
        <Search size={12} className="combobox-icon" />
        <input className="input input-sm" style={{ paddingLeft: 25 }} disabled placeholder="Search counterparty or account…" readOnly />
      </div>
    );
  }
  if (f.componentType === "date" || f.componentType === "settlement_date") {
    return <input className="input input-sm" type="date" disabled readOnly />;
  }
  if (f.componentType === "repeatable_grid") {
    const cols = f.gridColumns ?? [];
    return (
      <div className="fb-grid-mock">
        {cols.map((c) => (
          <span key={c.key} className="fb-grid-mock-col">{c.label}</span>
        ))}
        {cols.length === 0 && <span className="muted">Configure columns in side panel</span>}
      </div>
    );
  }
  return <input className="input input-sm" disabled placeholder={f.placeholder || `(${f.componentType})`} readOnly />;
}

export const FormBuilderStudio: React.FC<Props> = ({ doc, readOnly, documentTypes = [], onChange }) => {
  const [selectedFieldKey, setSelectedFieldKey] = useState<string | null>(doc.fields?.[0]?.key ?? null);
  const [selectedSectionId, setSelectedSectionId] = useState<string | null>(null);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("props");
  const [dragState, setDragState] = useState<DragPayload | null>(null);
  const [dropTarget, setDropTarget] = useState<{ sectionId: string; beforeFieldKey: string | null } | null>(null);

  const fieldsByKey = useMemo(() => {
    const map = new Map<string, any>();
    for (const f of doc.fields ?? []) map.set(f.key, f);
    return map;
  }, [doc.fields]);

  const placedKeys = useMemo(() => {
    const s = new Set<string>();
    for (const sec of doc.sections ?? []) {
      for (const k of sec.fieldKeys ?? []) s.add(k);
    }
    return s;
  }, [doc.sections]);

  const unassignedFields = useMemo(
    () => (doc.fields ?? []).filter((f: any) => !placedKeys.has(f.key)),
    [doc.fields, placedKeys]
  );

  const rulesCountByField = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of doc.rules ?? []) {
      if (r.when?.field) counts.set(r.when.field, (counts.get(r.when.field) ?? 0) + 1);
      for (const act of r.then ?? []) {
        if (act.target) counts.set(act.target, (counts.get(act.target) ?? 0) + 1);
      }
    }
    return counts;
  }, [doc.rules]);

  const selectedFieldIdx = useMemo(
    () => (selectedFieldKey ? (doc.fields ?? []).findIndex((f: any) => f.key === selectedFieldKey) : -1),
    [doc.fields, selectedFieldKey]
  );
  const selectedField = selectedFieldIdx >= 0 ? doc.fields[selectedFieldIdx] : null;

  const selectedSectionIdx = useMemo(
    () => (selectedSectionId ? (doc.sections ?? []).findIndex((s: any) => s.id === selectedSectionId) : -1),
    [doc.sections, selectedSectionId]
  );
  const selectedSection = selectedSectionIdx >= 0 ? doc.sections[selectedSectionIdx] : null;

  const fieldSectionId = (key: string): string => {
    const sec = (doc.sections ?? []).find((s: any) => (s.fieldKeys ?? []).includes(key));
    return sec?.id ?? "";
  };

  const paletteGroups = useMemo(() => {
    const groups: { name: string; items: PaletteItem[] }[] = [];
    for (const item of PALETTE_ITEMS) {
      let g = groups.find((x) => x.name === item.group);
      if (!g) {
        g = { name: item.group, items: [] };
        groups.push(g);
      }
      g.items.push(item);
    }
    return groups;
  }, []);

  // ---------------------------------------------------------------------------
  // Mutations: Insert / Move / Rename / Delete / Duplicate
  // ---------------------------------------------------------------------------
  const insertFromPalette = (paletteId: string, targetSectionId: string, beforeFieldKey: string | null) => {
    if (readOnly) return;
    const tpl = PALETTE_ITEMS.find((p) => p.id === paletteId);
    if (!tpl) return;
    const existing = new Set<string>((doc.fields ?? []).map((f: any) => f.key));
    const newKey = uniqueKey(tpl.id, existing);
    onChange((draft) => {
      const targetSec = draft.sections.find((s: any) => s.id === targetSectionId) ?? draft.sections[0];
      if (!targetSec) return;
      const newField = structuredClone({
        key: newKey,
        required: false,
        ...tpl.defaults,
      });
      draft.fields.push(newField);
      if (beforeFieldKey) {
        const idx = targetSec.fieldKeys.indexOf(beforeFieldKey);
        if (idx >= 0) targetSec.fieldKeys.splice(idx, 0, newKey);
        else targetSec.fieldKeys.push(newKey);
      } else {
        targetSec.fieldKeys.push(newKey);
      }
    });
    setSelectedFieldKey(newKey);
    setSelectedSectionId(null);
    setInspectorTab("props");
  };

  const moveField = (fieldKey: string, targetSectionId: string, beforeFieldKey: string | null) => {
    if (readOnly) return;
    if (beforeFieldKey === fieldKey) return;
    onChange((draft) => {
      for (const s of draft.sections) {
        s.fieldKeys = (s.fieldKeys ?? []).filter((k: string) => k !== fieldKey);
      }
      const targetSec = draft.sections.find((s: any) => s.id === targetSectionId) ?? draft.sections[0];
      if (!targetSec) return;
      if (beforeFieldKey) {
        const idx = targetSec.fieldKeys.indexOf(beforeFieldKey);
        if (idx >= 0) targetSec.fieldKeys.splice(idx, 0, fieldKey);
        else targetSec.fieldKeys.push(fieldKey);
      } else {
        targetSec.fieldKeys.push(fieldKey);
      }
    });
    setSelectedFieldKey(fieldKey);
    setSelectedSectionId(null);
  };

  const nudgeFieldInSection = (fieldKey: string, sectionId: string, dir: -1 | 1) => {
    if (readOnly) return;
    onChange((draft) => {
      const sec = draft.sections.find((s: any) => s.id === sectionId);
      if (!sec) return;
      const i = sec.fieldKeys.indexOf(fieldKey);
      const j = i + dir;
      if (i < 0 || j < 0 || j >= sec.fieldKeys.length) return;
      [sec.fieldKeys[i], sec.fieldKeys[j]] = [sec.fieldKeys[j], sec.fieldKeys[i]];
    });
  };

  const duplicateField = (fieldKey: string) => {
    if (readOnly) return;
    const orig = fieldsByKey.get(fieldKey);
    if (!orig) return;
    const existing = new Set<string>((doc.fields ?? []).map((f: any) => f.key));
    const copyKey = uniqueKey(`${fieldKey}_copy`, existing);
    onChange((draft) => {
      const copy = structuredClone(orig);
      copy.key = copyKey;
      copy.label = `${orig.label} (Copy)`;
      draft.fields.push(copy);
      const sec = draft.sections.find((s: any) => (s.fieldKeys ?? []).includes(fieldKey)) ?? draft.sections[0];
      if (sec) {
        const idx = sec.fieldKeys.indexOf(fieldKey);
        if (idx >= 0) sec.fieldKeys.splice(idx + 1, 0, copyKey);
        else sec.fieldKeys.push(copyKey);
      }
    });
    setSelectedFieldKey(copyKey);
    setSelectedSectionId(null);
    setInspectorTab("props");
  };

  const deleteField = (fieldKey: string) => {
    if (readOnly) return;
    onChange((draft) => {
      draft.fields = draft.fields.filter((f: any) => f.key !== fieldKey);
      for (const s of draft.sections) {
        s.fieldKeys = (s.fieldKeys ?? []).filter((k: string) => k !== fieldKey);
      }
    });
    if (selectedFieldKey === fieldKey) setSelectedFieldKey(null);
  };

  const renameFieldKey = (oldKey: string, newKey: string) => {
    onChange((draft) => {
      const f = draft.fields.find((x: any) => x.key === oldKey);
      if (!f) return;
      f.key = newKey;
      for (const s of draft.sections) {
        s.fieldKeys = (s.fieldKeys ?? []).map((k: string) => (k === oldKey ? newKey : k));
      }
      for (const r of draft.rules ?? []) {
        if (r.when?.field === oldKey) r.when.field = newKey;
        for (const a of r.then ?? []) {
          if (a.target === oldKey) a.target = newKey;
        }
      }
    });
    setSelectedFieldKey(newKey);
  };

  const addSection = () => {
    if (readOnly) return;
    const id = `sec_${Date.now().toString(36).slice(-4)}`;
    onChange((draft) => {
      draft.sections.push({ id, title: `New Section ${draft.sections.length + 1}`, columns: 2, collapsible: false, fieldKeys: [] });
    });
    setSelectedSectionId(id);
    setSelectedFieldKey(null);
    setInspectorTab("props");
  };

  const moveSection = (idx: number, dir: -1 | 1) => {
    if (readOnly) return;
    const target = idx + dir;
    if (target < 0 || target >= (doc.sections?.length ?? 0)) return;
    onChange((draft) => {
      [draft.sections[idx], draft.sections[target]] = [draft.sections[target], draft.sections[idx]];
    });
  };

  const deleteSection = (secId: string) => {
    if (readOnly || (doc.sections?.length ?? 0) <= 1) return;
    onChange((draft) => {
      const idx = draft.sections.findIndex((s: any) => s.id === secId);
      if (idx < 0) return;
      const orphans = draft.sections[idx].fieldKeys ?? [];
      draft.sections.splice(idx, 1);
      if (orphans.length > 0 && draft.sections[0]) {
        draft.sections[0].fieldKeys.push(...orphans);
      }
    });
    setSelectedSectionId(null);
  };

  // ---------------------------------------------------------------------------
  // HTML5 Drag & Drop Helpers
  // ---------------------------------------------------------------------------
  const startDrag = (e: React.DragEvent, payload: DragPayload) => {
    if (readOnly) {
      e.preventDefault();
      return;
    }
    setDragState(payload);
    e.dataTransfer.effectAllowed = payload.kind === "palette" ? "copy" : "move";
    e.dataTransfer.setData("application/x-srt-fb", JSON.stringify(payload));
  };

  const readDrag = (e: React.DragEvent): DragPayload | null => {
    if (dragState) return dragState;
    try {
      const raw = e.dataTransfer.getData("application/x-srt-fb");
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  };

  const endDrag = () => {
    setDragState(null);
    setDropTarget(null);
  };

  const handleDrop = (e: React.DragEvent, sectionId: string, beforeFieldKey: string | null) => {
    e.preventDefault();
    e.stopPropagation();
    const payload = readDrag(e);
    endDrag();
    if (!payload || readOnly) return;
    if (payload.kind === "palette") {
      insertFromPalette(payload.paletteId, sectionId, beforeFieldKey);
    } else {
      moveField(payload.fieldKey, sectionId, beforeFieldKey);
    }
  };

  const clearDropOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  };

  // ---------------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------------
  return (
    <div className="fb-studio">
      {/* LEFT: Component Palette */}
      <aside className="fb-palette">
        <div className="fb-pane-head">
          <span>Components</span>
          {readOnly && <span className="badge badge-warn">Locked</span>}
        </div>
        <div className="fb-palette-body">
          {!readOnly && (
            <div className="muted" style={{ fontSize: 11, marginBottom: 8 }}>
              Drag onto any section or click to add.
            </div>
          )}
          {paletteGroups.map((group) => (
            <div key={group.name} style={{ marginBottom: 10 }}>
              <div className="fb-palette-group">{group.name}</div>
              <div className="fb-palette-list">
                {group.items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`fb-palette-item ${readOnly ? "disabled" : ""}`}
                    draggable={!readOnly}
                    disabled={readOnly}
                    onDragStart={(e) => startDrag(e, { kind: "palette", paletteId: item.id })}
                    onDragEnd={endDrag}
                    onClick={() => {
                      const targetSec = selectedSectionId ?? (selectedFieldKey ? fieldSectionId(selectedFieldKey) : "") ?? doc.sections?.[0]?.id;
                      insertFromPalette(item.id, targetSec || doc.sections?.[0]?.id, null);
                    }}
                    title={`Drag or click to add ${item.label}`}
                  >
                    <span className="fb-palette-icon">{item.icon}</span>
                    <span>{item.label}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
        {!readOnly && (
          <div className="fb-palette-foot">
            <button type="button" className="btn btn-ghost btn-sm" style={{ width: "100%", justifyContent: "center" }} onClick={addSection}>
              <Plus size={13} /> Add Section
            </button>
          </div>
        )}
      </aside>

      {/* CENTER: WYSIWYG Page Layout Canvas */}
      <section className="fb-canvas">
        <div className="fb-canvas-header">
          <div>
            <div style={{ fontWeight: 700, fontSize: 14 }}>{doc.title || doc.requestTypeCode}</div>
            <div className="muted" style={{ fontSize: 11.5 }}>{doc.description || "Drag components from the left palette to shape the intake page layout."}</div>
          </div>
          <span className="badge mono">{doc.requestTypeCode}</span>
        </div>

        {(doc.sections ?? []).map((sec: any, sIdx: number) => {
          const cols = sec.columns ?? 2;
          const isSecSelected = selectedSectionId === sec.id && !selectedFieldKey;
          const isSecDrop = dropTarget?.sectionId === sec.id && dropTarget?.beforeFieldKey === null;

          return (
            <div
              key={`${sec.id}-${sIdx}`}
              className={`fb-section ${isSecSelected ? "selected" : ""} ${isSecDrop ? "drop-active" : ""}`}
              onDragOver={(e) => {
                clearDropOver(e);
                if (!readOnly && (dropTarget?.sectionId !== sec.id || dropTarget?.beforeFieldKey !== null)) {
                  setDropTarget({ sectionId: sec.id, beforeFieldKey: null });
                }
              }}
              onDrop={(e) => handleDrop(e, sec.id, null)}
            >
              <div
                className="fb-section-head"
                onClick={() => {
                  setSelectedSectionId(sec.id);
                  setSelectedFieldKey(null);
                  setInspectorTab("props");
                }}
              >
                <div className="row" style={{ gap: 6 }}>
                  <span className="fb-section-title">{sec.title}</span>
                  <span className="badge">{cols} col{cols > 1 ? "s" : ""}</span>
                  {sec.collapsible && <span className="badge">Collapsible</span>}
                </div>
                {!readOnly && (
                  <div className="row" style={{ gap: 2 }} onClick={(e) => e.stopPropagation()}>
                    <button type="button" className="icon-btn" title="Move section up" disabled={sIdx === 0} onClick={() => moveSection(sIdx, -1)}><ArrowUp size={13} /></button>
                    <button type="button" className="icon-btn" title="Move section down" disabled={sIdx === doc.sections.length - 1} onClick={() => moveSection(sIdx, 1)}><ArrowDown size={13} /></button>
                    <button type="button" className="icon-btn" title="Section settings" onClick={() => { setSelectedSectionId(sec.id); setSelectedFieldKey(null); setInspectorTab("props"); }}><Settings2 size={13} /></button>
                    {(doc.sections?.length ?? 0) > 1 && (
                      <button type="button" className="icon-btn" title="Delete section" onClick={() => deleteSection(sec.id)}><Trash2 size={13} /></button>
                    )}
                  </div>
                )}
              </div>

              <div className={`form-grid cols-${cols} fb-section-grid`}>
                {(sec.fieldKeys ?? []).map((fkey: string, fIdx: number) => {
                  const f = fieldsByKey.get(fkey);
                  if (!f) return null;
                  const span = Math.min(Math.max(f.colSpan ?? (f.componentType === "repeatable_grid" || f.componentType === "info_callout" ? cols : 1), 1), cols);
                  const spanClass = span >= cols && cols > 1 ? "field-full" : span === 2 && cols === 3 ? "fb-span-2" : "";
                  const isSel = selectedFieldKey === f.key;
                  const isDropBefore = dropTarget?.sectionId === sec.id && dropTarget?.beforeFieldKey === f.key;
                  const rc = rulesCountByField.get(f.key) ?? 0;

                  return (
                    <div
                      key={f.key}
                      className={`fb-field ${spanClass} ${isSel ? "selected" : ""} ${isDropBefore ? "drop-before" : ""}`}
                      draggable={!readOnly}
                      onDragStart={(e) => {
                        e.stopPropagation();
                        startDrag(e, { kind: "field", fieldKey: f.key, fromSectionId: sec.id });
                      }}
                      onDragEnd={endDrag}
                      onDragOver={(e) => {
                        clearDropOver(e);
                        if (!readOnly && (dropTarget?.sectionId !== sec.id || dropTarget?.beforeFieldKey !== f.key)) {
                          setDropTarget({ sectionId: sec.id, beforeFieldKey: f.key });
                        }
                      }}
                      onDrop={(e) => handleDrop(e, sec.id, f.key)}
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelectedFieldKey(f.key);
                        setSelectedSectionId(null);
                        setInspectorTab("props");
                      }}
                    >
                      <div className="fb-field-top">
                        <div className="row" style={{ gap: 4, minWidth: 0 }}>
                          {!readOnly && <GripVertical size={13} className="fb-grip" />}
                          {f.componentType !== "checkbox" && (
                            <span className="fb-field-label">
                              {f.label} {f.required && <span className="req">*</span>}
                            </span>
                          )}
                          {f.componentType === "checkbox" && (
                            <span className="fb-field-label muted mono" style={{ fontSize: 10.5 }}>{f.key}</span>
                          )}
                        </div>
                        <div className="row" style={{ gap: 2 }}>
                          {f.promotedColumn && <span className="fb-chip" title={`Promoted column: ${f.promotedColumn}`}>IDX</span>}
                          {f.access?.classification === "PII_SENSITIVE" && <span className="fb-chip fb-chip-warn" title="PII / Sensitive"><Lock size={9} /></span>}
                          {rc > 0 && <span className="fb-chip fb-chip-info" title={`Referenced by ${rc} rule(s)`}><Zap size={9} />{rc}</span>}
                          {!readOnly && isSel && (
                            <>
                              <button type="button" className="icon-btn" style={{ padding: 2 }} title="Move earlier" disabled={fIdx === 0} onClick={(e) => { e.stopPropagation(); nudgeFieldInSection(f.key, sec.id, -1); }}><ArrowUp size={11} /></button>
                              <button type="button" className="icon-btn" style={{ padding: 2 }} title="Move later" disabled={fIdx === sec.fieldKeys.length - 1} onClick={(e) => { e.stopPropagation(); nudgeFieldInSection(f.key, sec.id, 1); }}><ArrowDown size={11} /></button>
                              <button type="button" className="icon-btn" style={{ padding: 2 }} title="Duplicate" onClick={(e) => { e.stopPropagation(); duplicateField(f.key); }}><Copy size={11} /></button>
                              <button type="button" className="icon-btn" style={{ padding: 2 }} title="Delete" onClick={(e) => { e.stopPropagation(); deleteField(f.key); }}><Trash2 size={11} /></button>
                            </>
                          )}
                        </div>
                      </div>
                      {renderFieldMock(f)}
                      <div className="fb-field-meta mono">
                        <span>{f.key}</span>
                        <span>{f.componentType}</span>
                      </div>
                    </div>
                  );
                })}
                {(sec.fieldKeys ?? []).length === 0 && (
                  <div className="fb-dropzone field-full">
                    {readOnly ? "Empty section" : "Drop a component here from the left palette"}
                  </div>
                )}
              </div>
              {!readOnly && (sec.fieldKeys ?? []).length > 0 && (
                <div className="fb-section-foot-drop">
                  Drop here to append to “{sec.title}”
                </div>
              )}
            </div>
          );
        })}

        {unassignedFields.length > 0 && (
          <div className="fb-unassigned">
            <div className="muted" style={{ fontSize: 11, fontWeight: 700, marginBottom: 6 }}>
              HIDDEN / DERIVED FIELDS (NOT RENDERED ON LAYOUT)
            </div>
            <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
              {unassignedFields.map((f: any) => (
                <button
                  key={f.key}
                  type="button"
                  draggable={!readOnly}
                  onDragStart={(e) => startDrag(e, { kind: "field", fieldKey: f.key, fromSectionId: "" })}
                  onDragEnd={endDrag}
                  className={`fb-unassigned-chip ${selectedFieldKey === f.key ? "selected" : ""}`}
                  onClick={() => {
                    setSelectedFieldKey(f.key);
                    setSelectedSectionId(null);
                    setInspectorTab("props");
                  }}
                >
                  <span className="mono">{f.key}</span>
                  <span className="muted">({f.componentType})</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* RIGHT: Field / Section / Rules / Docs Side Panel */}
      <aside className="fb-inspector">
        <div className="fb-inspector-tabs">
          <button type="button" className={`fb-itab ${inspectorTab === "props" ? "active" : ""}`} onClick={() => setInspectorTab("props")}>
            <SlidersHorizontal size={12} /> Settings
          </button>
          <button type="button" className={`fb-itab ${inspectorTab === "rules" ? "active" : ""}`} onClick={() => setInspectorTab("rules")}>
            <Zap size={12} /> Rules ({(doc.rules ?? []).length})
          </button>
          <button type="button" className={`fb-itab ${inspectorTab === "docs" ? "active" : ""}`} onClick={() => setInspectorTab("docs")}>
            <FileText size={12} /> Docs ({(doc.documentRequirements ?? []).length})
          </button>
        </div>

        <div className="fb-inspector-body">
          {/* ---------------- PROPERTIES TAB ---------------- */}
          {inspectorTab === "props" && selectedField && (
            <div className="fb-prop-stack">
              <div className="row-between">
                <span className="badge badge-info">Field Settings</span>
                {!readOnly && (
                  <div className="row" style={{ gap: 4 }}>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => duplicateField(selectedField.key)} title="Duplicate"><Copy size={12} /></button>
                    <button type="button" className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => deleteField(selectedField.key)} title="Delete"><Trash2 size={12} /></button>
                  </div>
                )}
              </div>

              <div>
                <label className="field-label">Label</label>
                <input className="input input-sm" disabled={readOnly} value={selectedField.label ?? ""} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].label = e.target.value; })} />
              </div>

              <div>
                <label className="field-label">Field Key (snake_case)</label>
                <input className="input input-sm mono" disabled={readOnly} value={selectedField.key ?? ""} onChange={(e) => renameFieldKey(selectedField.key, e.target.value)} />
              </div>

              <div className="form-grid cols-2">
                <div>
                  <label className="field-label">Section</label>
                  <select className="input input-sm" disabled={readOnly} value={fieldSectionId(selectedField.key)} onChange={(e) => {
                    const secId = e.target.value;
                    if (!secId) {
                      onChange((d) => {
                        for (const s of d.sections) s.fieldKeys = (s.fieldKeys ?? []).filter((k: string) => k !== selectedField.key);
                      });
                    } else {
                      moveField(selectedField.key, secId, null);
                    }
                  }}>
                    <option value="">(Hidden / derived)</option>
                    {(doc.sections ?? []).map((s: any) => <option key={s.id} value={s.id}>{s.title}</option>)}
                  </select>
                </div>
                <div>
                  <label className="field-label">Width (Span)</label>
                  <select className="input input-sm" disabled={readOnly} value={selectedField.colSpan ?? 1} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].colSpan = Number(e.target.value); })}>
                    <option value={1}>1 column</option>
                    <option value={2}>2 columns</option>
                    <option value={3}>Full width (3)</option>
                  </select>
                </div>
              </div>

              <div className="form-grid cols-2">
                <div>
                  <label className="field-label">Data Type</label>
                  <select className="input input-sm" disabled={readOnly} value={selectedField.dataType} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].dataType = e.target.value; })}>
                    {DATA_TYPES.map((dt) => <option key={dt} value={dt}>{dt}</option>)}
                  </select>
                </div>
                <div>
                  <label className="field-label">Component</label>
                  <select className="input input-sm" disabled={readOnly} value={selectedField.componentType} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].componentType = e.target.value; })}>
                    {COMPONENT_TYPES.map((ct) => <option key={ct} value={ct}>{ct}</option>)}
                  </select>
                </div>
              </div>

              <div className="row" style={{ gap: 16 }}>
                <label className="row" style={{ fontSize: 12 }}>
                  <input type="checkbox" disabled={readOnly} checked={Boolean(selectedField.required)} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].required = e.target.checked; })} />
                  Required
                </label>
              </div>

              <div>
                <label className="field-label">Placeholder</label>
                <input className="input input-sm" disabled={readOnly} value={selectedField.placeholder ?? ""} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].placeholder = e.target.value || undefined; })} />
              </div>

              <div>
                <label className="field-label">Help Text</label>
                <textarea className="input input-sm" rows={2} disabled={readOnly} value={selectedField.helpText ?? ""} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].helpText = e.target.value || undefined; })} />
              </div>

              {(selectedField.componentType === "select" || selectedField.componentType === "multi_select" || selectedField.componentType === "radio") && (
                <div className="fb-prop-group">
                  <div className="row-between" style={{ marginBottom: 6 }}>
                    <label className="field-label" style={{ margin: 0 }}>Options</label>
                    {!readOnly && (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange((d) => {
                        d.fields[selectedFieldIdx].options = d.fields[selectedFieldIdx].options ?? [];
                        const n = d.fields[selectedFieldIdx].options.length + 1;
                        d.fields[selectedFieldIdx].options.push({ value: `OPT_${n}`, label: `Option ${n}` });
                      })}>
                        <Plus size={11} /> Add
                      </button>
                    )}
                  </div>
                  {(selectedField.options ?? []).map((opt: any, oIdx: number) => (
                    <div key={oIdx} className="row" style={{ gap: 4, marginBottom: 4 }}>
                      <input className="input input-sm mono" placeholder="VALUE" disabled={readOnly} value={opt.value} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].options[oIdx].value = e.target.value; })} />
                      <input className="input input-sm" placeholder="Label" disabled={readOnly} value={opt.label} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].options[oIdx].label = e.target.value; })} />
                      {!readOnly && (
                        <button type="button" className="icon-btn" onClick={() => onChange((d) => { d.fields[selectedFieldIdx].options.splice(oIdx, 1); })}><Trash2 size={12} /></button>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <div className="fb-prop-group">
                <div className="fb-palette-group">Data &amp; Lookup</div>
                <div style={{ marginBottom: 6 }}>
                  <label className="field-label">Promoted Column (Indexed)</label>
                  <select className="input input-sm mono" disabled={readOnly} value={selectedField.promotedColumn ?? ""} onChange={(e) => onChange((d) => {
                    if (e.target.value) d.fields[selectedFieldIdx].promotedColumn = e.target.value;
                    else delete d.fields[selectedFieldIdx].promotedColumn;
                  })}>
                    {PROMOTED_COLS.map((pc) => <option key={pc} value={pc}>{pc || "(JSONB payload only)"}</option>)}
                  </select>
                </div>
                <div>
                  <label className="field-label">Lookup Source</label>
                  <select className="input input-sm mono" disabled={readOnly} value={selectedField.lookupSource?.sourceKey ?? ""} onChange={(e) => onChange((d) => {
                    if (e.target.value) {
                      d.fields[selectedFieldIdx].lookupSource = { ...(d.fields[selectedFieldIdx].lookupSource ?? {}), sourceKey: e.target.value, searchable: true };
                    } else {
                      delete d.fields[selectedFieldIdx].lookupSource;
                    }
                  })}>
                    {LOOKUP_SOURCES.map((ls) => <option key={ls} value={ls}>{ls || "(None)"}</option>)}
                  </select>
                </div>
              </div>

              {selectedField.dataType === "repeatable_grid" && (
                <div className="fb-prop-group">
                  <div className="row-between" style={{ marginBottom: 6 }}>
                    <label className="field-label" style={{ margin: 0 }}>Grid Columns</label>
                    {!readOnly && (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange((d) => {
                        d.fields[selectedFieldIdx].gridColumns = d.fields[selectedFieldIdx].gridColumns ?? [];
                        const n = d.fields[selectedFieldIdx].gridColumns.length + 1;
                        d.fields[selectedFieldIdx].gridColumns.push({ key: `col_${n}`, label: `Column ${n}`, dataType: "string", componentType: "text" });
                      })}>
                        <Plus size={11} /> Add
                      </button>
                    )}
                  </div>
                  {(selectedField.gridColumns ?? []).map((col: any, cIdx: number) => (
                    <div key={cIdx} className="row" style={{ gap: 4, marginBottom: 4 }}>
                      <input className="input input-sm mono" placeholder="key" disabled={readOnly} value={col.key} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].gridColumns[cIdx].key = e.target.value; })} />
                      <input className="input input-sm" placeholder="Label" disabled={readOnly} value={col.label} onChange={(e) => onChange((d) => { d.fields[selectedFieldIdx].gridColumns[cIdx].label = e.target.value; })} />
                      {!readOnly && (
                        <button type="button" className="icon-btn" onClick={() => onChange((d) => { d.fields[selectedFieldIdx].gridColumns.splice(cIdx, 1); })}><Trash2 size={12} /></button>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <div className="fb-prop-group">
                <div className="fb-palette-group">Validation</div>
                <div style={{ marginBottom: 6 }}>
                  <label className="field-label">Regex Pattern</label>
                  <input className="input input-sm mono" disabled={readOnly} placeholder="^[A-Z0-9]+$" value={selectedField.validation?.pattern ?? ""} onChange={(e) => onChange((d) => {
                    d.fields[selectedFieldIdx].validation = { ...(d.fields[selectedFieldIdx].validation ?? {}), pattern: e.target.value || undefined };
                  })} />
                </div>
                <div className="form-grid cols-2">
                  <div>
                    <label className="field-label">Min Len / Val</label>
                    <input className="input input-sm" disabled={readOnly} value={selectedField.validation?.minLength ?? selectedField.validation?.min ?? ""} onChange={(e) => onChange((d) => {
                      const v = e.target.value;
                      d.fields[selectedFieldIdx].validation = { ...(d.fields[selectedFieldIdx].validation ?? {}) };
                      if (selectedField.dataType === "string") {
                        d.fields[selectedFieldIdx].validation.minLength = v ? Number(v) : undefined;
                      } else {
                        d.fields[selectedFieldIdx].validation.min = v || undefined;
                      }
                    })} />
                  </div>
                  <div>
                    <label className="field-label">Max Len / Val</label>
                    <input className="input input-sm" disabled={readOnly} value={selectedField.validation?.maxLength ?? selectedField.validation?.max ?? ""} onChange={(e) => onChange((d) => {
                      const v = e.target.value;
                      d.fields[selectedFieldIdx].validation = { ...(d.fields[selectedFieldIdx].validation ?? {}) };
                      if (selectedField.dataType === "string") {
                        d.fields[selectedFieldIdx].validation.maxLength = v ? Number(v) : undefined;
                      } else {
                        d.fields[selectedFieldIdx].validation.max = v || undefined;
                      }
                    })} />
                  </div>
                </div>
              </div>

              <div className="fb-prop-group">
                <div className="fb-palette-group">Access &amp; Sensitivity</div>
                <div style={{ marginBottom: 6 }}>
                  <label className="field-label">Classification</label>
                  <select className="input input-sm" disabled={readOnly} value={selectedField.access?.classification ?? "PUBLIC_INTERNAL"} onChange={(e) => onChange((d) => {
                    d.fields[selectedFieldIdx].access = { ...(d.fields[selectedFieldIdx].access ?? {}), classification: e.target.value };
                  })}>
                    <option value="PUBLIC_INTERNAL">PUBLIC_INTERNAL</option>
                    <option value="CONFIDENTIAL">CONFIDENTIAL</option>
                    <option value="PII_SENSITIVE">PII_SENSITIVE</option>
                    <option value="RESTRICTED_MNPI">RESTRICTED_MNPI</option>
                  </select>
                </div>
                <div>
                  <label className="field-label">Mask Pattern (if restricted)</label>
                  <input className="input input-sm mono" disabled={readOnly} placeholder="**** **** {last4}" value={selectedField.access?.maskPattern ?? ""} onChange={(e) => onChange((d) => {
                    d.fields[selectedFieldIdx].access = { ...(d.fields[selectedFieldIdx].access ?? {}), maskPattern: e.target.value || undefined };
                  })} />
                </div>
              </div>
            </div>
          )}

          {inspectorTab === "props" && !selectedField && selectedSection && (
            <div className="fb-prop-stack">
              <div className="row-between">
                <span className="badge badge-info">Section Settings</span>
                {!readOnly && (doc.sections?.length ?? 0) > 1 && (
                  <button type="button" className="btn btn-ghost btn-sm" style={{ color: "#b91c1c" }} onClick={() => deleteSection(selectedSection.id)}>
                    <Trash2 size={12} /> Delete
                  </button>
                )}
              </div>
              <div>
                <label className="field-label">Section Title</label>
                <input className="input input-sm" disabled={readOnly} value={selectedSection.title ?? ""} onChange={(e) => onChange((d) => { d.sections[selectedSectionIdx].title = e.target.value; })} />
              </div>
              <div>
                <label className="field-label">Section ID</label>
                <input className="input input-sm mono" disabled={readOnly} value={selectedSection.id ?? ""} onChange={(e) => {
                  const newId = e.target.value;
                  onChange((d) => { d.sections[selectedSectionIdx].id = newId; });
                  setSelectedSectionId(newId);
                }} />
              </div>
              <div>
                <label className="field-label">Grid Columns</label>
                <select className="input input-sm" disabled={readOnly} value={selectedSection.columns ?? 2} onChange={(e) => onChange((d) => { d.sections[selectedSectionIdx].columns = Number(e.target.value); })}>
                  <option value={1}>1 column</option>
                  <option value={2}>2 columns</option>
                  <option value={3}>3 columns</option>
                </select>
              </div>
              <label className="row" style={{ fontSize: 12 }}>
                <input type="checkbox" disabled={readOnly} checked={Boolean(selectedSection.collapsible)} onChange={(e) => onChange((d) => { d.sections[selectedSectionIdx].collapsible = e.target.checked; })} />
                Collapsible section
              </label>
              <div>
                <label className="field-label">Description</label>
                <textarea className="input input-sm" rows={2} disabled={readOnly} value={selectedSection.description ?? ""} onChange={(e) => onChange((d) => { d.sections[selectedSectionIdx].description = e.target.value || undefined; })} />
              </div>
            </div>
          )}

          {inspectorTab === "props" && !selectedField && !selectedSection && (
            <div className="muted center" style={{ padding: 24, fontSize: 12 }}>
              Select any field or section header on the layout canvas to edit its settings.
            </div>
          )}

          {/* ---------------- RULES TAB ---------------- */}
          {inspectorTab === "rules" && (
            <div className="fb-prop-stack">
              <div className="row-between">
                <span className="muted" style={{ fontSize: 11.5 }}>Declarative AST rules (no JS)</span>
                {!readOnly && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange((d) => {
                    const fk = d.fields[0]?.key ?? "";
                    d.rules = d.rules ?? [];
                    d.rules.push({ id: `rule_${d.rules.length + 1}`, description: "", when: { field: fk, op: "eq", value: "" }, then: [{ action: "require", target: fk }] });
                  })}>
                    <Plus size={11} /> Add
                  </button>
                )}
              </div>
              {(doc.rules ?? []).map((rule: any, rIdx: number) => (
                <div key={`${rule.id}-${rIdx}`} className="fb-prop-group">
                  <div className="row-between" style={{ marginBottom: 4 }}>
                    <span className="mono" style={{ fontSize: 10.5, fontWeight: 700 }}>{rule.id}</span>
                    {!readOnly && <button type="button" className="icon-btn" onClick={() => onChange((d) => { d.rules.splice(rIdx, 1); })}><Trash2 size={12} /></button>}
                  </div>
                  <input className="input input-sm" style={{ marginBottom: 4 }} disabled={readOnly} placeholder="Description" value={rule.description ?? ""} onChange={(e) => onChange((d) => { d.rules[rIdx].description = e.target.value; })} />
                  {rule.when?.field ? (
                    <>
                      <div className="fb-palette-group" style={{ marginTop: 4 }}>When</div>
                      <select className="input input-sm" style={{ marginBottom: 4 }} disabled={readOnly} value={rule.when.field} onChange={(e) => onChange((d) => { d.rules[rIdx].when.field = e.target.value; })}>
                        {(doc.fields ?? []).map((fld: any) => <option key={fld.key} value={fld.key}>{fld.key}</option>)}
                      </select>
                      <div className="row" style={{ gap: 4, marginBottom: 4 }}>
                        <select className="input input-sm" style={{ width: 96 }} disabled={readOnly} value={rule.when.op} onChange={(e) => onChange((d) => { d.rules[rIdx].when.op = e.target.value; })}>
                          {AST_OPS.map((op) => <option key={op} value={op}>{op}</option>)}
                        </select>
                        <input className="input input-sm" disabled={readOnly} placeholder="value" value={formatRuleValue(rule.when.value)} onChange={(e) => onChange((d) => { d.rules[rIdx].when.value = parseRuleValue(d.rules[rIdx].when.op, e.target.value); })} />
                      </div>
                    </>
                  ) : (
                    <div className="muted" style={{ fontSize: 11 }}>Compound predicate — edit in JSON mode.</div>
                  )}
                  <div className="fb-palette-group" style={{ marginTop: 4 }}>Then</div>
                  {(rule.then ?? []).map((act: any, aIdx: number) => (
                    <div key={aIdx} style={{ marginBottom: 4 }}>
                      <div className="row" style={{ gap: 4, marginBottom: 3 }}>
                        <select className="input input-sm" disabled={readOnly} value={act.action} onChange={(e) => onChange((d) => { d.rules[rIdx].then[aIdx].action = e.target.value; })}>
                          {RULE_ACTIONS.map((ra) => <option key={ra} value={ra}>{ra}</option>)}
                        </select>
                        <select className="input input-sm" disabled={readOnly} value={act.target} onChange={(e) => onChange((d) => { d.rules[rIdx].then[aIdx].target = e.target.value; })}>
                          {(doc.fields ?? []).map((fld: any) => <option key={fld.key} value={fld.key}>{fld.key}</option>)}
                        </select>
                      </div>
                      {act.action === "showWarningBanner" && (
                        <input className="input input-sm" disabled={readOnly} placeholder="Warning message…" value={act.message ?? ""} onChange={(e) => onChange((d) => { d.rules[rIdx].then[aIdx].message = e.target.value; })} />
                      )}
                    </div>
                  ))}
                </div>
              ))}
              {(doc.rules ?? []).length === 0 && <div className="muted center" style={{ padding: 14, fontSize: 12 }}>No conditional rules yet.</div>}
            </div>
          )}

          {/* ---------------- DOCS TAB ---------------- */}
          {inspectorTab === "docs" && (
            <div className="fb-prop-stack">
              <div className="row-between">
                <span className="muted" style={{ fontSize: 11.5 }}>From document-service registry</span>
                {!readOnly && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange((d) => {
                    d.documentRequirements = d.documentRequirements ?? [];
                    const existing = new Set((d.documentRequirements ?? []).map((x: any) => x.documentType));
                    const nextDt = documentTypes.find((dt) => dt.active !== false && !existing.has(dt.code))
                      ?? documentTypes.find((dt) => dt.active !== false);
                    d.documentRequirements.push({
                      documentType: nextDt?.code ?? "SUPPORTING_DOCUMENT",
                      label: nextDt?.label ?? "General Supporting Document",
                      required: true,
                      ...(nextDt?.verificationChecklist?.length ? { verificationChecklist: nextDt.verificationChecklist } : {}),
                    });
                  })}>
                    <Plus size={11} /> Add
                  </button>
                )}
              </div>
              {(doc.documentRequirements ?? []).map((dr: any, dIdx: number) => (
                <div key={dIdx} className="fb-prop-group">
                  <div className="row-between" style={{ marginBottom: 4, gap: 4 }}>
                    <select
                      className="input input-sm mono"
                      disabled={readOnly}
                      value={dr.documentType}
                      onChange={(e) => {
                        const code = e.target.value;
                        const match = documentTypes.find((dt) => dt.code === code);
                        onChange((d) => {
                          d.documentRequirements[dIdx].documentType = code;
                          if (match) {
                            d.documentRequirements[dIdx].label = match.label;
                            if (match.verificationChecklist?.length) {
                              d.documentRequirements[dIdx].verificationChecklist = match.verificationChecklist;
                            }
                          }
                        });
                      }}
                    >
                      {!documentTypes.some((dt) => dt.code === dr.documentType) && (
                        <option value={dr.documentType}>{dr.documentType} (unregistered)</option>
                      )}
                      {documentTypes.filter((dt) => dt.active !== false || dt.code === dr.documentType).map((dt) => (
                        <option key={dt.code} value={dt.code}>{dt.code} — {dt.label}</option>
                      ))}
                    </select>
                    {!readOnly && <button type="button" className="icon-btn" onClick={() => onChange((d) => { d.documentRequirements.splice(dIdx, 1); })}><Trash2 size={12} /></button>}
                  </div>
                  <input className="input input-sm" style={{ marginBottom: 4 }} disabled={readOnly} value={dr.label} onChange={(e) => onChange((d) => { d.documentRequirements[dIdx].label = e.target.value; })} />
                  <label className="row" style={{ fontSize: 11.5 }}>
                    <input type="checkbox" disabled={readOnly} checked={Boolean(dr.required)} onChange={(e) => onChange((d) => { d.documentRequirements[dIdx].required = e.target.checked; })} />
                    Required for submission
                  </label>
                </div>
              ))}
              {(doc.documentRequirements ?? []).length === 0 && <div className="muted center" style={{ padding: 14, fontSize: 12 }}>No required documents yet.</div>}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
};
