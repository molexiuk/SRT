import type { FileFormatPolicy } from "./types";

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

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(bytes >= 10 * 1024 * 1024 ? 0 : 1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

export function safeHttpUrl(raw: string | null | undefined): string | null {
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
