import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { evalPredicate } from "../frontend/web/src/components/dynamic-form/astEval.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const fixture = JSON.parse(fs.readFileSync(path.join(__dirname, "golden", "ast-vectors.json"), "utf8"));

for (const vec of fixture.vectors) {
  const actual = evalPredicate(vec.predicate ?? undefined, vec.data);
  assert.equal(actual, vec.expected, `TS AST vector failed: ${vec.name} (got ${actual}, expected ${vec.expected})`);
}

console.log(`TS golden AST vectors passed: ${fixture.vectors.length}/${fixture.vectors.length}`);
