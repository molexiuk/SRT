"""SRT Declarative Rules & AST Engine Service — FastAPI composition root."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from srt_common.auth import AuthContext, require_auth
from srt_common.errors import ProblemError, register_problem_handlers

from app.config import MAX_RULES_COUNT, SERVICE_NAME, SERVICE_TITLE, SERVICE_VERSION
from app.engine import (
    USING_RE2,
    RuleValidationError,
    eval_predicate,
    evaluate_form_rules,
    validate_ast_predicate,
    validate_payload_against_schema,
)


class EvaluatePredicateReq(BaseModel):
    predicate: dict[str, Any] | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class EvaluateBatchPredicatesReq(BaseModel):
    items: list[EvaluatePredicateReq] = Field(default_factory=list)


class EvaluateFormReq(BaseModel):
    schemaDocument: dict[str, Any]
    payload: dict[str, Any] = Field(default_factory=dict)
    mode: str = Field(default="SUBMIT")


class ValidatePredicateReq(BaseModel):
    predicates: list[dict[str, Any]] = Field(default_factory=list)
    patterns: list[dict[str, str]] = Field(default_factory=list)


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION)
register_problem_handlers(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, Any]:
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@app.get("/health/ready")
async def health_ready() -> dict[str, Any]:
    return {
        "status": "ready",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "checks": {"re2": "ok" if USING_RE2 else "stdlib_local_only"},
    }


@app.post("/v1/rules/evaluate")
async def evaluate_predicate_route(
    body: EvaluatePredicateReq,
    _ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    try:
        matched = eval_predicate(body.predicate, body.data)
    except RuleValidationError as exc:
        raise ProblemError(400, "ERR_RULE_INVALID", str(exc)) from exc
    return {"matched": matched}


@app.post("/v1/rules/evaluate-batch")
async def evaluate_batch_route(
    body: EvaluateBatchPredicatesReq,
    _ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    if len(body.items) > MAX_RULES_COUNT:
        raise ProblemError(400, "ERR_TOO_MANY_RULES", f"At most {MAX_RULES_COUNT} predicates per batch")
    results: list[bool] = []
    try:
        for item in body.items:
            results.append(eval_predicate(item.predicate, item.data))
    except RuleValidationError as exc:
        raise ProblemError(400, "ERR_RULE_INVALID", str(exc)) from exc
    return {"results": results}


@app.post("/v1/rules/evaluate-form")
async def evaluate_form_route(
    body: EvaluateFormReq,
    _ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    try:
        derived = evaluate_form_rules(body.schemaDocument, body.payload)
        validation = validate_payload_against_schema(body.schemaDocument, body.payload, mode=body.mode)
    except RuleValidationError as exc:
        raise ProblemError(400, "ERR_RULE_INVALID", str(exc)) from exc
    return {
        **validation,
        "fieldStates": derived["field_states"],
    }


@app.post("/v1/rules/validate")
async def validate_rules_route(
    body: ValidatePredicateReq,
    _ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    from app.engine import _compile_safe_regex

    errors: list[dict[str, str]] = []
    if len(body.predicates) > MAX_RULES_COUNT:
        raise ProblemError(400, "ERR_TOO_MANY_RULES", f"At most {MAX_RULES_COUNT} predicates allowed")
    for item in body.predicates:
        path = str(item.get("path", "predicate"))
        errors.extend(validate_ast_predicate(item.get("predicate"), path=path))
    for pat_item in body.patterns:
        path = str(pat_item.get("field", "pattern"))
        try:
            _compile_safe_regex(str(pat_item.get("pattern", "")))
        except RuleValidationError as exc:
            errors.append({"field": path, "message": str(exc)})
    return {"valid": len(errors) == 0, "errors": errors, "usingRe2": USING_RE2}
