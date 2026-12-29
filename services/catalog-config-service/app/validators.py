"""Structural, AST, DAG cycle/SoD, and SLA validators for catalog-config-service."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections import deque
from typing import Any

from srt_common.errors import ProblemError

from app.config import (
    FIELD_KEY_RE,
    PRIORITIES,
    TASK_CODE_RE,
    VALID_AST_OPS,
    VALID_COMPONENT_TYPES,
    VALID_DATA_TYPES,
    VALID_QUEUE_MODES,
    VALID_RULE_ACTIONS,
    VALID_TASK_TYPES,
)


def sha256_json(obj: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode("utf-8")).hexdigest()


def catalog_agg_id(code: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"srt:catalog:{code}"))


def validate_ast_predicate(pred: Any, path: str, errors: list[dict[str, str]]) -> None:
    if pred is None or pred == {}:
        return
    if not isinstance(pred, dict):
        errors.append({"field": path, "message": "Condition predicate must be a JSON object"})
        return
    for logic in ("all", "any"):
        if logic in pred:
            if not isinstance(pred[logic], list):
                errors.append({"field": f"{path}.{logic}", "message": f"'{logic}' must be an array"})
            else:
                for idx, item in enumerate(pred[logic]):
                    validate_ast_predicate(item, f"{path}.{logic}[{idx}]", errors)
            return
    if "not" in pred:
        validate_ast_predicate(pred["not"], f"{path}.not", errors)
        return
    field = pred.get("field")
    op = pred.get("op")
    if not field or not isinstance(field, str):
        errors.append({"field": f"{path}.field", "message": "Leaf predicate requires a string 'field'"})
    if op not in VALID_AST_OPS:
        errors.append({"field": f"{path}.op", "message": f"Unsupported operator {op!r}"})
    elif op == "matches":
        pat = pred.get("value")
        if not isinstance(pat, str):
            errors.append({"field": f"{path}.value", "message": "'matches' operator requires a regex string"})
        else:
            try:
                re.compile(pat)
            except re.error as exc:
                errors.append({"field": f"{path}.value", "message": f"Invalid regex: {exc}"})
    elif op in ("in", "notIn") and not isinstance(pred.get("value"), list):
        errors.append({"field": f"{path}.value", "message": f"Operator {op!r} requires an array value"})


def validate_form_schema(doc: Any, expected_code: str) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    if not isinstance(doc, dict):
        return [{"field": "schemaDocument", "message": "Form schema must be a JSON object"}]
    if doc.get("schemaFormatVersion") != "1.0":
        errors.append({"field": "schemaFormatVersion", "message": "schemaFormatVersion must be '1.0'"})
    if doc.get("requestTypeCode") != expected_code:
        errors.append({"field": "requestTypeCode", "message": f"requestTypeCode must match '{expected_code}'"})
    if not doc.get("title"):
        errors.append({"field": "title", "message": "Form schema title is required"})
    if not doc.get("assetClassCode"):
        errors.append({"field": "assetClassCode", "message": "assetClassCode is required"})

    fields = doc.get("fields")
    field_keys: set[str] = set()
    if not isinstance(fields, list) or len(fields) == 0:
        errors.append({"field": "fields", "message": "At least one field definition is required"})
    else:
        for idx, f in enumerate(fields):
            fp = f"fields[{idx}]"
            if not isinstance(f, dict):
                errors.append({"field": fp, "message": "Field must be an object"})
                continue
            key = f.get("key", "")
            if not isinstance(key, str) or not FIELD_KEY_RE.match(key):
                errors.append({"field": f"{fp}.key", "message": f"Invalid field key {key!r} (lowercase snake_case required)"})
            elif key in field_keys:
                errors.append({"field": f"{fp}.key", "message": f"Duplicate field key {key!r}"})
            else:
                field_keys.add(key)
            if not f.get("label"):
                errors.append({"field": f"{fp}.label", "message": "Field label is required"})
            if f.get("dataType") not in VALID_DATA_TYPES:
                errors.append({"field": f"{fp}.dataType", "message": f"Unsupported dataType {f.get('dataType')!r}"})
            if f.get("componentType") not in VALID_COMPONENT_TYPES:
                errors.append({"field": f"{fp}.componentType", "message": f"Unsupported componentType {f.get('componentType')!r}"})
            val = f.get("validation")
            if isinstance(val, dict) and val.get("pattern"):
                try:
                    re.compile(str(val["pattern"]))
                except re.error as exc:
                    errors.append({"field": f"{fp}.validation.pattern", "message": f"Invalid regex: {exc}"})

    sections = doc.get("sections")
    if not isinstance(sections, list) or len(sections) == 0:
        errors.append({"field": "sections", "message": "At least one section is required"})
    else:
        sec_ids: set[str] = set()
        for idx, sec in enumerate(sections):
            sp = f"sections[{idx}]"
            if not isinstance(sec, dict):
                errors.append({"field": sp, "message": "Section must be an object"})
                continue
            sid = sec.get("id")
            if not sid:
                errors.append({"field": f"{sp}.id", "message": "Section id is required"})
            elif sid in sec_ids:
                errors.append({"field": f"{sp}.id", "message": f"Duplicate section id {sid!r}"})
            else:
                sec_ids.add(sid)
            if not sec.get("title"):
                errors.append({"field": f"{sp}.title", "message": "Section title is required"})
            fkeys = sec.get("fieldKeys")
            if not isinstance(fkeys, list) or len(fkeys) == 0:
                errors.append({"field": f"{sp}.fieldKeys", "message": "Section must include at least one fieldKey"})
            else:
                for fk in fkeys:
                    if field_keys and fk not in field_keys:
                        errors.append({"field": f"{sp}.fieldKeys", "message": f"Unknown fieldKey {fk!r}"})

    for idx, rule in enumerate(doc.get("rules") or []):
        rp = f"rules[{idx}]"
        if not isinstance(rule, dict):
            errors.append({"field": rp, "message": "Rule must be an object"})
            continue
        validate_ast_predicate(rule.get("when"), f"{rp}.when", errors)
        acts = rule.get("then")
        if not isinstance(acts, list) or len(acts) == 0:
            errors.append({"field": f"{rp}.then", "message": "Rule requires at least one action"})
        else:
            for aidx, act in enumerate(acts):
                if not isinstance(act, dict) or act.get("action") not in VALID_RULE_ACTIONS:
                    errors.append({"field": f"{rp}.then[{aidx}].action", "message": f"Unsupported action {act.get('action') if isinstance(act, dict) else act!r}"})
                elif not act.get("target"):
                    errors.append({"field": f"{rp}.then[{aidx}].target", "message": "Action target is required"})

    for idx, dr in enumerate(doc.get("documentRequirements") or []):
        dp = f"documentRequirements[{idx}]"
        if not isinstance(dr, dict) or not dr.get("documentType") or not dr.get("label"):
            errors.append({"field": dp, "message": "Document requirement needs documentType and label"})
            continue
        if dr.get("when"):
            validate_ast_predicate(dr.get("when"), f"{dp}.when", errors)
    return errors


def validate_workflow_template(doc: Any, expected_code: str) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    if not isinstance(doc, dict):
        return [{"field": "templateDocument", "message": "Workflow template must be a JSON object"}]
    if doc.get("templateFormatVersion") != "1.0":
        errors.append({"field": "templateFormatVersion", "message": "templateFormatVersion must be '1.0'"})
    if doc.get("requestTypeCode") != expected_code:
        errors.append({"field": "requestTypeCode", "message": f"requestTypeCode must match '{expected_code}'"})
    if not doc.get("name"):
        errors.append({"field": "name", "message": "Workflow template name is required"})

    tasks = doc.get("tasks")
    if not isinstance(tasks, list) or len(tasks) == 0:
        errors.append({"field": "tasks", "message": "At least one task is required"})
        return errors

    task_codes: set[str] = set()
    for idx, t in enumerate(tasks):
        tp = f"tasks[{idx}]"
        if not isinstance(t, dict):
            errors.append({"field": tp, "message": "Task must be an object"})
            continue
        tcode = t.get("taskCode", "")
        if not isinstance(tcode, str) or not TASK_CODE_RE.match(tcode):
            errors.append({"field": f"{tp}.taskCode", "message": f"Invalid taskCode {tcode!r} (UPPER_SNAKE_CASE required)"})
        elif tcode in task_codes:
            errors.append({"field": f"{tp}.taskCode", "message": f"Duplicate taskCode {tcode!r}"})
        else:
            task_codes.add(tcode)
        if not t.get("title"):
            errors.append({"field": f"{tp}.title", "message": "Task title is required"})
        if t.get("taskType") not in VALID_TASK_TYPES:
            errors.append({"field": f"{tp}.taskType", "message": f"Unsupported taskType {t.get('taskType')!r}"})
        qb = t.get("queueBinding")
        if not isinstance(qb, dict) or qb.get("mode") not in VALID_QUEUE_MODES:
            errors.append({"field": f"{tp}.queueBinding.mode", "message": "queueBinding.mode must be INHERIT_REQUEST_QUEUE, FIXED_QUEUE_CODE, or ROUTING_RULE_KEY"})
        if t.get("activationCondition"):
            validate_ast_predicate(t.get("activationCondition"), f"{tp}.activationCondition", errors)

    for idx, t in enumerate(tasks):
        if not isinstance(t, dict):
            continue
        tcode = t.get("taskCode", "")
        for ref in t.get("distinctFromTaskCodes") or []:
            if ref == tcode:
                errors.append({"field": f"tasks[{idx}].distinctFromTaskCodes", "message": f"Task {tcode} cannot reference itself in distinctFromTaskCodes"})
            elif ref not in task_codes:
                errors.append({"field": f"tasks[{idx}].distinctFromTaskCodes", "message": f"Unknown task reference {ref!r}"})
        reopen = t.get("onRejectReopenTaskCode")
        if reopen and reopen not in task_codes:
            errors.append({"field": f"tasks[{idx}].onRejectReopenTaskCode", "message": f"Unknown reopen task {reopen!r}"})

    edges = doc.get("edges")
    if not isinstance(edges, list):
        errors.append({"field": "edges", "message": "edges must be an array"})
        return errors

    adj: dict[str, list[str]] = {c: [] for c in task_codes}
    indeg: dict[str, int] = {c: 0 for c in task_codes}
    seen_edges: set[tuple[str, str]] = set()
    for idx, e in enumerate(edges):
        ep = f"edges[{idx}]"
        if not isinstance(e, dict):
            errors.append({"field": ep, "message": "Edge must be an object"})
            continue
        src, dst = e.get("from"), e.get("to")
        if src not in task_codes or dst not in task_codes:
            errors.append({"field": ep, "message": f"Edge references unknown task ({src!r} -> {dst!r})"})
            continue
        if src == dst:
            errors.append({"field": ep, "message": f"Self-loop detected on task {src!r}"})
            continue
        if (src, dst) not in seen_edges:
            seen_edges.add((src, dst))
            adj[src].append(dst)
            indeg[dst] += 1

    # Kahn's algorithm cycle detection
    q = deque([c for c, d in indeg.items() if d == 0])
    visited = 0
    while q:
        cur = q.popleft()
        visited += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    if visited < len(task_codes):
        errors.append({"field": "edges", "message": "Workflow graph contains a cycle; DAG must be acyclic"})
    return errors


def validate_sla_targets(targets: dict[str, dict[str, float]]) -> None:
    for p in PRIORITIES:
        t = targets.get(p)
        if not isinstance(t, dict) or float(t.get("slaHours", 0)) <= 0 or float(t.get("olaHours", 0)) <= 0:
            raise ProblemError(
                400, "ERR_SLA_TARGETS_INVALID", f"priorityTargets.{p} must define positive slaHours and olaHours"
            )
