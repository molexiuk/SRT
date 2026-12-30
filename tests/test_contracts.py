"""Contract, JSON Schema Draft 2020-12, OpenAPI 3.1, and AsyncAPI 3.0 validation tests.

Runs purely on Python stdlib on local developer machines, and automatically enables
full `jsonschema.Draft202012Validator` validation when `jsonschema` is installed in CI.
"""

from __future__ import annotations

import json
import pathlib
import re
import unittest
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTRACTS = ROOT / "contracts"
OPENAPI_DIR = CONTRACTS / "openapi"
SCHEMAS_DIR = CONTRACTS / "schemas"
EXAMPLES_DIR = SCHEMAS_DIR / "examples"
EVENTS_DIR = CONTRACTS / "events"


def _resolve_local_ref(doc: dict[str, Any], ref: str, registry: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if ref.startswith("#/"):
        node: Any = doc
        for part in ref[2:].split("/"):
            node = node[part]
        return node
    base, _, frag = ref.partition("#/")
    target_doc = registry[base]
    node = target_doc
    if frag:
        for part in frag.split("/"):
            node = node[part]
    return node


def _validate_subset(
    instance: Any,
    schema: dict[str, Any],
    root_doc: dict[str, Any],
    registry: dict[str, dict[str, Any]],
    path: str,
    errors: list[str],
) -> None:
    if "$ref" in schema:
        ref = schema["$ref"]
        try:
            target = _resolve_local_ref(root_doc, ref, registry)
        except Exception as exc:
            errors.append(f"{path}: broken $ref {ref!r} ({exc})")
            return
        target_root = root_doc if ref.startswith("#/") else registry[ref.partition("#/")[0]]
        _validate_subset(instance, target, target_root, registry, path, errors)
        return

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")
        return

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: value {instance!r} not in enum {schema['enum']!r}")
        return

    stype = schema.get("type")
    types = stype if isinstance(stype, list) else ([stype] if stype else [])
    if types:
        type_ok = any(
            (t == "object" and isinstance(instance, dict))
            or (t == "array" and isinstance(instance, list))
            or (t == "string" and isinstance(instance, str))
            or (t == "boolean" and isinstance(instance, bool))
            or (t == "integer" and isinstance(instance, int) and not isinstance(instance, bool))
            or (t == "number" and isinstance(instance, (int, float)) and not isinstance(instance, bool))
            or (t == "null" and instance is None)
            for t in types
        )
        if not type_ok:
            errors.append(f"{path}: expected type {types}, got {type(instance).__name__}")
            return

    if isinstance(instance, str) and "pattern" in schema:
        if re.search(schema["pattern"], instance) is None:
            errors.append(f"{path}: {instance!r} does not match pattern {schema['pattern']!r}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} < minimum {schema['minimum']}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: length {len(instance)} < minItems {schema['minItems']}")
        if "items" in schema:
            for idx, item in enumerate(instance):
                _validate_subset(item, schema["items"], root_doc, registry, f"{path}[{idx}]", errors)

    if isinstance(instance, dict):
        for req in schema.get("required", []):
            if req not in instance:
                errors.append(f"{path}: missing required key {req!r}")
        props = schema.get("properties", {})
        addl = schema.get("additionalProperties", True)
        for k, v in instance.items():
            if k in props:
                _validate_subset(v, props[k], root_doc, registry, f"{path}.{k}", errors)
            elif addl is False:
                errors.append(f"{path}: unexpected additional property {k!r}")
            elif isinstance(addl, dict):
                _validate_subset(v, addl, root_doc, registry, f"{path}.{k}", errors)


def _check_all_json_refs(node: Any, root_doc: dict[str, Any], registry: dict[str, dict[str, Any]], path: str, errors: list[str]) -> None:
    if isinstance(node, dict):
        if "$ref" in node and isinstance(node["$ref"], str):
            try:
                _resolve_local_ref(root_doc, node["$ref"], registry)
            except Exception as exc:
                errors.append(f"{path}: broken $ref {node['$ref']!r} ({exc})")
        for k, v in node.items():
            _check_all_json_refs(v, root_doc, registry, f"{path}.{k}", errors)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _check_all_json_refs(item, root_doc, registry, f"{path}[{idx}]", errors)


class TestContractsAndSchemas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema_files = [
            EVENTS_DIR / "event-envelope.schema.json",
            SCHEMAS_DIR / "dynamic-form-schema.json",
            SCHEMAS_DIR / "workflow-template.schema.json",
        ]
        cls.schemas = {str(p): json.loads(p.read_text(encoding="utf-8")) for p in cls.schema_files}
        cls.registry = {doc["$id"]: doc for doc in cls.schemas.values()}

    def test_json_schemas_draft_2020_12_and_refs(self) -> None:
        self.assertEqual(len(self.registry), 3, "Expected 3 unique $id Draft 2020-12 schemas")
        for path_str, doc in self.schemas.items():
            with self.subTest(schema=pathlib.Path(path_str).name):
                self.assertEqual(doc.get("$schema"), "https://json-schema.org/draft/2020-12/schema")
                self.assertTrue(doc.get("title"))
                errors: list[str] = []
                _check_all_json_refs(doc, doc, self.registry, "$", errors)
                self.assertEqual(errors, [])

    def test_dynamic_form_examples_conform_to_schema(self) -> None:
        form_schema = self.schemas[str(SCHEMAS_DIR / "dynamic-form-schema.json")]
        examples = sorted(EXAMPLES_DIR.glob("*.json"))
        self.assertGreaterEqual(len(examples), 3)

        try:
            import jsonschema  # type: ignore
            from referencing import Registry, Resource  # type: ignore

            ref_reg = Registry().with_resources(
                [(doc["$id"], Resource.from_contents(doc)) for doc in self.schemas.values()]
            )
            validator = jsonschema.Draft202012Validator(form_schema, registry=ref_reg)
        except ImportError:
            validator = None

        for ex_path in examples:
            with self.subTest(example=ex_path.name):
                doc = json.loads(ex_path.read_text(encoding="utf-8"))
                errors: list[str] = []
                _validate_subset(doc, form_schema, form_schema, self.registry, "$", errors)
                self.assertEqual(errors, [], f"{ex_path.name} failed schema validation: {errors}")
                if validator is not None:
                    js_errs = [e.message for e in validator.iter_errors(doc)]
                    self.assertEqual(js_errs, [], f"{ex_path.name} failed Draft202012Validator: {js_errs}")

                # Semantic integrity: every section fieldKey must exist in fields[]
                field_keys = {f["key"] for f in doc["fields"]}
                for sec in doc["sections"]:
                    for fk in sec["fieldKeys"]:
                        self.assertIn(fk, field_keys, f"{ex_path.name}: section {sec['id']} references unknown field {fk}")

    def test_event_envelope_and_asyncapi_require_srttenantid(self) -> None:
        env_schema = self.schemas[str(EVENTS_DIR / "event-envelope.schema.json")]
        self.assertFalse(env_schema.get("additionalProperties", True))
        self.assertIn("srttenantid", env_schema["required"])
        self.assertEqual(env_schema["properties"]["srttenantid"]["format"], "uuid")

        asyncapi_text = (EVENTS_DIR / "asyncapi.yaml").read_text(encoding="utf-8")
        self.assertRegex(asyncapi_text, r"(?m)^asyncapi:\s*3\.0\.0\s*$")
        self.assertIn("srt.events.v1", asyncapi_text)
        self.assertIn("srt.dlx.v1", asyncapi_text)
        self.assertIn("srttenantid", asyncapi_text)
        self.assertIn("workflow.sla.warning.v1", asyncapi_text)
        self.assertIn("workflow.sla.breached.v1", asyncapi_text)

        # Verify every local #/components/... $ref inside asyncapi.yaml points to a declared key
        for m in re.finditer(r'\$ref:\s*["\']?(#/[^"\'\s}]+)["\']?', asyncapi_text):
            ref_target = m.group(1).split("/")[-1]
            self.assertRegex(asyncapi_text, rf"(?m)^\s+{re.escape(ref_target)}:", f"asyncapi.yaml missing ref target {ref_target}")

        # Verify zero stale SRM branding
        self.assertIsNone(re.search(r"\bSRM\b|srm-", asyncapi_text))

    def test_openapi_specs_structure_and_refs(self) -> None:
        specs = sorted(OPENAPI_DIR.glob("*.yaml"))
        self.assertEqual(len(specs), 13, f"Expected 13 OpenAPI specs, found {[s.name for s in specs]}")
        for spec_path in specs:
            with self.subTest(spec=spec_path.name):
                text = spec_path.read_text(encoding="utf-8")
                self.assertRegex(text, r"(?m)^openapi:\s*3\.1\.0\s*$")
                self.assertRegex(text, r"(?m)^info:\s*$")
                self.assertRegex(text, r"(?m)^\s+title:\s+\S+")
                self.assertRegex(text, r"(?m)^\s+version:\s+\S+")
                self.assertRegex(text, r"(?m)^paths:\s*$")
                self.assertIsNone(re.search(r"\bSRM\b|srm-", text), f"Stale SRM reference in {spec_path.name}")
                for m in re.finditer(r'\$ref:\s*["\']?(#/[^"\'\s}]+)["\']?', text):
                    ref_target = m.group(1).split("/")[-1]
                    self.assertRegex(
                        text,
                        rf"(?m)^\s+{re.escape(ref_target)}:",
                        f"{spec_path.name} missing local $ref target {m.group(1)}",
                    )


if __name__ == "__main__":
    unittest.main()
