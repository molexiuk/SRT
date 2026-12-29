"""Safe declarative JSON AST evaluator shared across catalog & request services.

Mirrors the TypeScript evaluator in frontend/web/src/components/dynamic-form/astEval.ts.
Never uses eval() or exec().
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return None


def eval_predicate(predicate: dict[str, Any] | None, data: dict[str, Any]) -> bool:
    """Evaluate a declarative AST predicate against form payload values."""
    if not predicate:
        return True

    if "all" in predicate:
        return all(eval_predicate(p, data) for p in predicate["all"])
    if "any" in predicate:
        return any(eval_predicate(p, data) for p in predicate["any"])
    if "not" in predicate:
        return not eval_predicate(predicate["not"], data)

    field = predicate.get("field")
    op = predicate.get("op")
    expected = predicate.get("value")
    if not field or not op:
        return True

    actual = data.get(field)

    if op == "isEmpty":
        return actual is None or actual == "" or actual == []
    if op == "notEmpty":
        return actual is not None and actual != "" and actual != []
    if op == "eq":
        return actual == expected
    if op == "neq":
        return actual != expected
    if op == "in":
        return isinstance(expected, list) and actual in expected
    if op == "notIn":
        return isinstance(expected, list) and actual not in expected
    if op in ("gt", "gte", "lt", "lte"):
        da, de = _to_decimal(actual), _to_decimal(expected)
        if da is None or de is None:
            return False
        if op == "gt":
            return da > de
        if op == "gte":
            return da >= de
        if op == "lt":
            return da < de
        return da <= de
    if op == "matches":
        if actual is None or not isinstance(expected, str):
            return False
        return re.search(expected, str(actual)) is not None

    return False


def evaluate_form_rules(
    schema_doc: dict[str, Any], payload: dict[str, Any]
) -> dict[str, Any]:
    """Compute effective visibility, requiredness, warnings, barrier tags, and required docs."""
    fields = {f["key"]: f for f in schema_doc.get("fields", [])}
    state: dict[str, dict[str, Any]] = {
        key: {
            "visible": True,
            "required": bool(defn.get("required", False)),
            "disabled": False,
        }
        for key, defn in fields.items()
    }
    warnings: list[dict[str, str]] = []
    barrier_tags: set[str] = set()

    for rule in schema_doc.get("rules", []):
        if eval_predicate(rule.get("when"), payload):
            for action in rule.get("then", []):
                act = action.get("action")
                target = action.get("target")
                if act == "show" and target in state:
                    state[target]["visible"] = True
                elif act == "hide" and target in state:
                    state[target]["visible"] = False
                elif act == "require" and target in state:
                    state[target]["required"] = True
                elif act == "unrequire" and target in state:
                    state[target]["required"] = False
                elif act == "enable" and target in state:
                    state[target]["disabled"] = False
                elif act == "disable" and target in state:
                    state[target]["disabled"] = True
                elif act == "showWarningBanner":
                    warnings.append(
                        {"target": str(target), "message": str(action.get("message", ""))}
                    )
                elif act == "addBarrierTag" and action.get("value"):
                    barrier_tags.add(str(action["value"]))

    required_docs: list[str] = []
    for doc_req in schema_doc.get("documentRequirements", []):
        if doc_req.get("required"):
            required_docs.append(doc_req["documentType"])
        elif doc_req.get("when") and eval_predicate(doc_req["when"], payload):
            required_docs.append(doc_req["documentType"])

    return {
        "field_states": state,
        "warnings": warnings,
        "barrier_tags": sorted(barrier_tags),
        "required_document_types": sorted(set(required_docs)),
    }


def validate_payload_against_schema(
    schema_doc: dict[str, Any], payload: dict[str, Any], mode: str = "SUBMIT"
) -> dict[str, Any]:
    """Authoritatively validate dynamic form payload & extract promoted SQL columns."""
    derived = evaluate_form_rules(schema_doc, payload)
    field_states = derived["field_states"]
    errors: list[dict[str, str]] = []
    promoted: dict[str, Any] = {}

    for field in schema_doc.get("fields", []):
        key = field["key"]
        fstate = field_states[key]
        val = payload.get(key)
        is_empty = val is None or val == "" or val == []

        if fstate["visible"] and fstate["required"] and is_empty and mode == "SUBMIT":
            errors.append(
                {
                    "field": key,
                    "code": "ERR_REQUIRED",
                    "message": f"{field['label']} is required.",
                }
            )
            continue

        if is_empty:
            continue

        validation = field.get("validation") or {}
        if field["dataType"] == "enum":
            allowed = {o["value"] for o in field.get("options", [])}
            if allowed and val not in allowed:
                errors.append(
                    {
                        "field": key,
                        "code": "ERR_INVALID_OPTION",
                        "message": f"{field['label']} must be one of {sorted(allowed)}.",
                    }
                )

        if isinstance(val, str):
            min_len = validation.get("minLength")
            max_len = validation.get("maxLength")
            pattern = validation.get("pattern")
            if min_len is not None and len(val) < int(min_len):
                errors.append(
                    {
                        "field": key,
                        "code": "ERR_MIN_LENGTH",
                        "message": f"{field['label']} must be at least {min_len} characters.",
                    }
                )
            if max_len is not None and len(val) > int(max_len):
                errors.append(
                    {
                        "field": key,
                        "code": "ERR_MAX_LENGTH",
                        "message": f"{field['label']} must be at most {max_len} characters.",
                    }
                )
            if pattern and re.fullmatch(pattern, val) is None:
                errors.append(
                    {
                        "field": key,
                        "code": "ERR_PATTERN",
                        "message": f"{field['label']} has an invalid format.",
                    }
                )

        if field["dataType"] == "currency_amount":
            dec = _to_decimal(val)
            min_v = _to_decimal(validation.get("min"))
            if dec is None:
                errors.append(
                    {
                        "field": key,
                        "code": "ERR_INVALID_DECIMAL",
                        "message": f"{field['label']} must be a valid decimal string.",
                    }
                )
            elif min_v is not None and dec < min_v:
                errors.append(
                    {
                        "field": key,
                        "code": "ERR_MIN_VALUE",
                        "message": f"{field['label']} must be >= {min_v}.",
                    }
                )

        if field["dataType"] == "repeatable_grid" and isinstance(val, list):
            grid_cols = field.get("gridColumns", [])
            for idx, row in enumerate(val):
                if not isinstance(row, dict):
                    errors.append(
                        {"field": f"{key}[{idx}]", "code": "ERR_ROW_TYPE", "message": "Invalid row."}
                    )
                    continue
                for col in grid_cols:
                    if col.get("required") and (row.get(col["key"]) is None or row.get(col["key"]) == ""):
                        errors.append(
                            {
                                "field": f"{key}[{idx}].{col['key']}",
                                "code": "ERR_REQUIRED",
                                "message": f"{col['label']} is required in row {idx + 1}.",
                            }
                        )

        promoted_col = field.get("promotedColumn")
        if promoted_col and fstate["visible"]:
            promoted[promoted_col] = str(val) if field["dataType"] == "currency_amount" else val

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "promotedColumns": promoted,
        "requiredDocumentTypes": derived["required_document_types"],
        "computedBarrierTags": derived["barrier_tags"],
        "warnings": derived["warnings"],
    }
