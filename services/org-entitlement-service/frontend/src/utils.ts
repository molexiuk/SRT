import type { OrgUnit } from "./types";

export function parseTags(raw: string): string[] {
  return [
    ...new Set(
      raw
        .split(",")
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean),
    ),
  ];
}

export function formatTags(tags?: string[]): string {
  return (tags ?? []).join(", ");
}

export function buildIndentedOrgList(units: OrgUnit[]): (OrgUnit & { depth: number })[] {
  const byParent = new Map<string | null, OrgUnit[]>();
  const ids = new Set(units.map((u) => u.id));
  for (const u of units) {
    const p = u.parentId && ids.has(u.parentId) ? u.parentId : null;
    if (!byParent.has(p)) byParent.set(p, []);
    byParent.get(p)!.push(u);
  }
  const out: (OrgUnit & { depth: number })[] = [];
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

export function groupPermissions(perms: string[]): [string, string[]][] {
  const map = new Map<string, string[]>();
  for (const p of perms) {
    const grp = p.split(":")[0] || "other";
    if (!map.has(grp)) map.set(grp, []);
    map.get(grp)!.push(p);
  }
  return [...map.entries()].sort(([a], [b]) => a.localeCompare(b));
}
