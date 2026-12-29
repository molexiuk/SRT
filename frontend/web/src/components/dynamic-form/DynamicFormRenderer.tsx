import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Plus, Search, Trash2, X } from "lucide-react";
import { apiFetch } from "../../api/client";
import { computeFormState, FormFieldDef, FormSchema } from "./astEval";

interface LookupItem {
  value: string;
  label: string;
  meta?: Record<string, any>;
}

interface Props {
  schema: FormSchema;
  values: Record<string, any>;
  onChange: (next: Record<string, any>) => void;
  readOnly?: boolean;
  fieldErrors?: Record<string, string>;
  maskedFields?: string[];
}

interface ComboboxProps {
  field: FormFieldDef;
  value: string;
  values: Record<string, any>;
  disabled: boolean;
  onSelect: (item: LookupItem | null) => void;
}

const AccountLookupCombobox: React.FC<ComboboxProps> = ({ field, value, values, disabled, onSelect }) => {
  const sourceKey = field.lookupSource?.sourceKey ?? "accounts";
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<LookupItem[]>([]);
  const [selected, setSelected] = useState<LookupItem | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  useEffect(() => {
    if (disabled) return;
    const handle = window.setTimeout(() => {
      const qs = new URLSearchParams({ limit: "25" });
      if (query.trim()) qs.set("q", query.trim());
      apiFetch<{ items: LookupItem[] }>(`/catalog/lookups/${sourceKey}?${qs.toString()}`)
        .then((res) => {
          setItems(res.items);
          if (value && !selected) {
            const match = res.items.find((x) => x.value === value);
            if (match) setSelected(match);
          }
        })
        .catch(() => {});
    }, 180);
    return () => window.clearTimeout(handle);
  }, [sourceKey, query, disabled, value]);

  if (disabled) {
    const cpty = values.counterparty_id ? ` (${values.counterparty_id})` : "";
    return <input className="input" value={value ? `${value}${cpty}` : ""} disabled readOnly />;
  }

  const displayText = selected && selected.value === value ? `${selected.meta?.customerName ?? ""} · ${selected.value}` : query;

  return (
    <div ref={wrapRef} className="combobox">
      <div className="combobox-input-wrap">
        <Search size={14} className="combobox-icon" />
        <input
          className="input combobox-input"
          type="text"
          value={displayText}
          placeholder="Search counterparty, LEI, MDM ID, account code, or name…"
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            const nextText = e.target.value;
            setQuery(nextText);
            setOpen(true);
            if (selected || value) {
              setSelected(null);
              onSelect(null);
            }
          }}
        />
        {(value || query) && (
          <button
            type="button"
            className="combobox-clear"
            title="Clear selection"
            onClick={() => {
              setQuery("");
              setSelected(null);
              onSelect(null);
              setOpen(true);
            }}
          >
            <X size={13} />
          </button>
        )}
      </div>
      {open && (
        <div className="combobox-menu">
          {items.length === 0 && <div className="combobox-empty">No matching accounts found.</div>}
          {items.map((item) => (
            <button
              key={item.value}
              type="button"
              className={`combobox-option${item.value === value ? " selected" : ""}`}
              onClick={() => {
                setSelected(item);
                setQuery("");
                setOpen(false);
                onSelect(item);
              }}
            >
              <div className="combobox-opt-top">
                <strong>{item.meta?.customerName ?? item.value}</strong>
                <span className="mono badge badge-info">{item.value}</span>
              </div>
              <div className="combobox-opt-sub">
                {item.meta?.accountName ?? item.label}
                {item.meta?.currency ? ` · ${item.meta.currency}` : ""}
                {item.meta?.accountType ? ` · ${item.meta.accountType}` : ""}
                {item.meta?.customerCode ? ` · ${item.meta.customerCode}` : ""}
                {item.meta?.kycStatus ? ` · KYC: ${item.meta.kycStatus}` : ""}
              </div>
            </button>
          ))}
        </div>
      )}
      {selected && selected.value === value ? (
        <div className="field-help combobox-selected-hint">
          Account: <span className="mono">{selected.value}</span>
          {selected.meta?.customerName ? ` · Counterparty: ${selected.meta.customerName} (${selected.meta.customerCode})` : ""}
          {selected.meta?.kycStatus ? ` · KYC: ${selected.meta.kycStatus}` : ""}
        </div>
      ) : (
        query.trim().length > 0 && !value && (
          <div className="field-help" style={{ color: "#b45309" }}>
            Select a specific account from the list to continue.
          </div>
        )
      )}
    </div>
  );
};

export const DynamicFormRenderer: React.FC<Props> = ({
  schema,
  values,
  onChange,
  readOnly = false,
  fieldErrors = {},
  maskedFields = [],
}) => {
  const { states, warnings, requiredDocs } = computeFormState(schema, values);
  const fieldsByKey = Object.fromEntries(schema.fields.map((f) => [f.key, f]));
  const [lookups, setLookups] = useState<Record<string, LookupItem[]>>({});

  useEffect(() => {
    for (const f of schema.fields) {
      if (f.componentType === "account_lookup") continue;
      const src = f.lookupSource?.sourceKey;
      if (!src) continue;
      apiFetch<{ items: LookupItem[] }>(`/catalog/lookups/${src}?limit=50`)
        .then((res) => setLookups((prev) => ({ ...prev, [src]: res.items })))
        .catch(() => {});
    }
  }, [schema]);

  const setVal = (key: string, val: any) => onChange({ ...values, [key]: val });

  const renderField = (f: FormFieldDef) => {
    const st = states[f.key];
    if (!st?.visible) return null;
    const isMasked = maskedFields.includes(f.key);
    const val = values[f.key] ?? "";
    const disabled = readOnly || st.disabled || isMasked;
    const err = fieldErrors[f.key];

    if (f.dataType === "repeatable_grid") {
      const rows: Record<string, any>[] = Array.isArray(values[f.key]) ? values[f.key] : [];
      const cols = f.gridColumns ?? [];
      return (
        <div key={f.key} className="field field-full">
          <label className="field-label">
            {f.label} {st.required && <span className="req">*</span>}
          </label>
          <div className="grid-box">
            <table className="mini-table">
              <thead>
                <tr>
                  {cols.map((c) => (
                    <th key={c.key}>{c.label}</th>
                  ))}
                  {!disabled && <th style={{ width: 44 }} />}
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 && (
                  <tr>
                    <td colSpan={cols.length + 1} className="muted center">No rows added yet.</td>
                  </tr>
                )}
                {rows.map((row, idx) => (
                  <tr key={idx}>
                    {cols.map((c) => (
                      <td key={c.key}>
                        <input
                          className="input input-sm"
                          type={c.dataType === "date" ? "date" : "text"}
                          value={row[c.key] ?? ""}
                          disabled={disabled}
                          onChange={(e) => {
                            const next = rows.map((r, i) => (i === idx ? { ...r, [c.key]: e.target.value } : r));
                            setVal(f.key, next);
                          }}
                        />
                      </td>
                    ))}
                    {!disabled && (
                      <td>
                        <button
                          type="button"
                          className="icon-btn"
                          onClick={() => setVal(f.key, rows.filter((_, i) => i !== idx))}
                          title="Remove row"
                        >
                          <Trash2 size={14} />
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
            {!disabled && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setVal(f.key, [...rows, {}])}
              >
                <Plus size={14} /> Add row
              </button>
            )}
          </div>
          {err && <div className="field-error">{err}</div>}
        </div>
      );
    }

    if (f.componentType === "checkbox") {
      return (
        <div key={f.key} className="field field-check">
          <label className="check-label">
            <input
              type="checkbox"
              checked={Boolean(values[f.key])}
              disabled={disabled}
              onChange={(e) => setVal(f.key, e.target.checked)}
            />
            <span>{f.label}</span>
          </label>
        </div>
      );
    }

    let control: React.ReactNode;
    if (f.componentType === "account_lookup") {
      control = (
        <AccountLookupCombobox
          field={f}
          value={String(val)}
          values={values}
          disabled={disabled}
          onSelect={(item) => {
            const next: Record<string, any> = { ...values, [f.key]: item ? item.value : "" };
            const autoFill = f.lookupSource?.autoFill ?? {};
            for (const [targetField, metaKey] of Object.entries(autoFill)) {
              next[targetField] = item?.meta?.[metaKey] ?? "";
            }
            onChange(next);
          }}
        />
      );
    } else if (f.componentType === "select" || f.componentType === "radio") {
      control = (
        <select className="input" value={val} disabled={disabled} onChange={(e) => setVal(f.key, e.target.value)}>
          <option value="">Select…</option>
          {(f.options ?? []).map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      );
    } else if (f.componentType === "entity_lookup") {
      const opts = lookups[f.lookupSource?.sourceKey ?? ""] ?? [];
      control = (
        <select className="input" value={val} disabled={disabled} onChange={(e) => setVal(f.key, e.target.value)}>
          <option value="">Select {f.label}…</option>
          {opts.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      );
    } else if (f.componentType === "textarea") {
      control = (
        <textarea
          className="input"
          rows={3}
          value={val}
          disabled={disabled}
          placeholder={f.placeholder}
          onChange={(e) => setVal(f.key, e.target.value)}
        />
      );
    } else {
      control = (
        <input
          className="input"
          type={f.dataType === "date" ? "date" : "text"}
          value={val}
          disabled={disabled}
          placeholder={f.placeholder ?? (f.dataType === "currency_amount" ? "e.g., 12500000.00" : "")}
          onChange={(e) => setVal(f.key, e.target.value)}
        />
      );
    }

    return (
      <div key={f.key} className="field">
        <label className="field-label">
          {f.label} {st.required && <span className="req">*</span>}
          {isMasked && <span className="badge badge-warn">Masked PII</span>}
        </label>
        {control}
        {f.helpText && <div className="field-help">{f.helpText}</div>}
        {err && <div className="field-error">{err}</div>}
      </div>
    );
  };

  return (
    <div className="dyn-form">
      {schema.sections.map((sec) => {
        const cols = sec.columns ?? 2;
        const secWarnings = warnings[sec.id] ?? [];
        return (
          <div key={sec.id} className="card section-card">
            <h4 className="section-title">{sec.title}</h4>
            {secWarnings.map((w, i) => (
              <div key={i} className="banner banner-warn">
                <AlertTriangle size={15} /> {w}
              </div>
            ))}
            <div className={`form-grid cols-${cols}`}>
              {sec.fieldKeys.map((fk) => (fieldsByKey[fk] ? renderField(fieldsByKey[fk]) : null))}
            </div>
          </div>
        );
      })}
      {!readOnly && requiredDocs.length > 0 && (
        <div className="banner banner-info">
          <strong>Required supporting documents after submission:</strong>{" "}
          {requiredDocs.map((d) => d.label).join(" · ")} (upload directly via MO or send a secure one-time client link).
        </div>
      )}
    </div>
  );
};
