/**
 * Safe declarative JSON AST evaluator — mirrors services/_common/srt_common/ast_eval.py.
 * Never uses eval() or Function().
 */
export interface AstPredicate {
  all?: AstPredicate[];
  any?: AstPredicate[];
  not?: AstPredicate;
  field?: string;
  op?: "eq" | "neq" | "in" | "notIn" | "gt" | "gte" | "lt" | "lte" | "isEmpty" | "notEmpty" | "matches";
  value?: unknown;
}

export interface FormFieldDef {
  key: string;
  label: string;
  helpText?: string;
  placeholder?: string;
  dataType: string;
  componentType: string;
  required?: boolean;
  colSpan?: number;
  options?: { value: string; label: string }[];
  lookupSource?: { sourceKey: string; dependsOn?: string[]; searchable?: boolean; autoFill?: Record<string, string> };
  validation?: { pattern?: string; minLength?: number; maxLength?: number; min?: string | number; max?: string | number; calendarWarningCode?: string };
  gridColumns?: FormFieldDef[];
  defaultValue?: unknown;
  access?: { visibility?: string; classification?: string; readPermissions?: string[]; maskPattern?: string };
}

export interface FormSchema {
  requestTypeCode: string;
  title: string;
  description?: string;
  assetClassCode: string;
  sections: { id: string; title: string; description?: string; columns?: number; collapsible?: boolean; fieldKeys: string[] }[];
  fields: FormFieldDef[];
  rules?: { id: string; description?: string; when: AstPredicate; then: { action: string; target: string; message?: string; value?: unknown }[] }[];
  documentRequirements?: { documentType: string; label: string; description?: string; required: boolean; when?: AstPredicate; verificationChecklist?: { checkKey: string; label: string }[] }[];
}

export function evalPredicate(pred: AstPredicate | undefined, data: Record<string, unknown>): boolean {
  if (!pred) return true;
  if (pred.all) return pred.all.every((p) => evalPredicate(p, data));
  if (pred.any) return pred.any.some((p) => evalPredicate(p, data));
  if (pred.not) return !evalPredicate(pred.not, data);
  if (!pred.field || !pred.op) return true;

  const actual = data[pred.field];
  const expected = pred.value;
  switch (pred.op) {
    case "isEmpty":
      return actual === undefined || actual === null || actual === "" || (Array.isArray(actual) && actual.length === 0);
    case "notEmpty":
      return actual !== undefined && actual !== null && actual !== "" && !(Array.isArray(actual) && actual.length === 0);
    case "eq":
      return actual === expected;
    case "neq":
      return actual !== expected;
    case "in":
      return Array.isArray(expected) && expected.includes(actual);
    case "notIn":
      return Array.isArray(expected) && !expected.includes(actual);
    case "gt":
    case "gte":
    case "lt":
    case "lte": {
      if (actual === undefined || actual === null || actual === "" || expected === undefined || expected === null || expected === "") {
        return false;
      }
      const a = Number(actual);
      const b = Number(expected);
      if (Number.isNaN(a) || Number.isNaN(b)) return false;
      if (pred.op === "gt") return a > b;
      if (pred.op === "gte") return a >= b;
      if (pred.op === "lt") return a < b;
      return a <= b;
    }
    case "matches":
      return typeof expected === "string" && actual != null && new RegExp(expected).test(String(actual));
    default:
      return false;
  }
}

export function computeFormState(schema: FormSchema, values: Record<string, unknown>) {
  const states: Record<string, { visible: boolean; required: boolean; disabled: boolean }> = {};
  for (const f of schema.fields) {
    states[f.key] = { visible: true, required: Boolean(f.required), disabled: false };
  }
  const warnings: Record<string, string[]> = {};
  for (const rule of schema.rules ?? []) {
    if (evalPredicate(rule.when, values)) {
      for (const act of rule.then) {
        if (act.action === "show" && states[act.target]) states[act.target].visible = true;
        if (act.action === "hide" && states[act.target]) states[act.target].visible = false;
        if (act.action === "require" && states[act.target]) states[act.target].required = true;
        if (act.action === "unrequire" && states[act.target]) states[act.target].required = false;
        if (act.action === "disable" && states[act.target]) states[act.target].disabled = true;
        if (act.action === "enable" && states[act.target]) states[act.target].disabled = false;
        if (act.action === "showWarningBanner" && act.message) {
          warnings[act.target] = [...(warnings[act.target] ?? []), act.message];
        }
      }
    }
  }
  const requiredDocs = (schema.documentRequirements ?? []).filter(
    (d) => d.required || (d.when && evalPredicate(d.when, values)),
  );
  return { states, warnings, requiredDocs };
}
