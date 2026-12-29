/** Pure display helpers driven exclusively by document-service's /v1/file-formats policy. */

export interface FileFormatPolicy {
  mimeType: string;
  label: string;
  category: string;
  extensions: string[];
  validatorKind: string;
  maxSizeBytes: number;
  enabled: boolean;
}

export function formatMimeLabels(mimes: string[], formats: FileFormatPolicy[]): string {
  const byMime = new Map<string, string>(formats.map((f) => [f.mimeType, f.label]));
  const seen = new Set<string>();
  const labels: string[] = [];
  for (const m of mimes) {
    const lbl = byMime.get(m) ?? m.split("/").pop()?.toUpperCase() ?? m;
    if (!seen.has(lbl)) {
      seen.add(lbl);
      labels.push(lbl);
    }
  }
  return labels.join(", ");
}

export function buildAcceptAttr(mimes: string[] | undefined, formats: FileFormatPolicy[]): string | undefined {
  const allowed = mimes?.length ? new Set(mimes) : null;
  const exts = new Set<string>();
  for (const f of formats) {
    if (!f.enabled) continue;
    if (allowed && !allowed.has(f.mimeType)) continue;
    for (const ext of f.extensions ?? []) exts.add(`.${ext.replace(/^\./, "")}`);
  }
  return exts.size > 0 ? [...exts].join(",") : undefined;
}
