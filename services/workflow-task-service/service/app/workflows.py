"""Deterministic Temporal workflow orchestrating multi-task CIB/Capital Markets cases.

All I/O happens inside activities (never inside the workflow class).
Handles parallel DAG branches, conditional task skipping, document collection/verification
signals, rework loops on rejection, four-eyes approval signals, and cancellation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from temporalio import workflow


@dataclass
class StartWorkflowInput:
    workflow_id: str
    request_id: str
    request_number: str
    template_version_id: str
    template_doc: dict[str, Any]
    owner_org_id: str
    owner_team_id: str
    owner_queue_id: str
    routing_attributes: dict[str, Any] = field(default_factory=dict)
    correlation_id: str = ""
    actor_user_id: str = ""
    sla_due_at: str | None = None
    sla_created_at: str | None = None
    sla_calendar_code: str = "GLOBAL"
    sla_warning_thresholds: list[int] = field(default_factory=lambda: [75, 90, 100])
    tenant_id: str = "00000000-0000-4000-9000-000000000001"
    requester_user_id: str | None = None
    legal_entity_id: str | None = None
    sensitivity_tier: str = "PUBLIC_INTERNAL"
    barrier_tags: list[str] = field(default_factory=list)


def _parse_utc(iso_str: str | None) -> datetime | None:
    if not iso_str:
        return None
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@workflow.defn(name="ServiceRequestWorkflow")
class ServiceRequestWorkflow:
    def __init__(self) -> None:
        self._task_states: dict[str, str] = {}
        self._doc_verified: set[str] = set()
        self._cancelled: bool = False
        self._pending_events: list[tuple[str, dict[str, Any]]] = []
        self._sla_due_at: str | None = None
        self._sla_created_at: str | None = None
        self._sla_calendar_code: str = "GLOBAL"
        self._sla_thresholds: list[int] = [75, 90, 100]
        self._fired_sla_thresholds: set[int] = set()

    @workflow.signal
    def task_action(self, payload: dict[str, Any]) -> None:
        """Signals: complete | approve | reject | doc_verified | doc_rejected | cancel."""
        self._pending_events.append((payload.get("action", ""), payload))

    @workflow.signal
    def document_verified(self, payload: dict[str, Any]) -> None:
        doc_type = payload.get("documentType")
        if doc_type:
            self._doc_verified.add(doc_type)
        self._pending_events.append(("doc_verified", payload))

    @workflow.signal
    def document_rejected(self, payload: dict[str, Any]) -> None:
        doc_type = payload.get("documentType")
        if doc_type in self._doc_verified:
            self._doc_verified.discard(doc_type)
        self._pending_events.append(("doc_rejected", payload))

    @workflow.signal
    def cancel_workflow(self) -> None:
        self._cancelled = True
        self._pending_events.append(("cancel", {}))

    @workflow.signal
    def update_sla(self, payload: dict[str, Any]) -> None:
        if payload.get("slaDueAt"):
            self._sla_due_at = payload["slaDueAt"]
            if payload.get("slaCreatedAt"):
                self._sla_created_at = payload["slaCreatedAt"]
            if payload.get("slaCalendarCode"):
                self._sla_calendar_code = payload["slaCalendarCode"]
            self._fired_sla_thresholds.clear()
            self._pending_events.append(("sla_updated", payload))

    @workflow.query
    def get_state(self) -> dict[str, Any]:
        return {
            "taskStates": self._task_states,
            "verifiedDocumentTypes": sorted(self._doc_verified),
            "cancelled": self._cancelled,
            "slaDueAt": self._sla_due_at,
            "slaCalendarCode": self._sla_calendar_code,
            "firedSlaThresholds": sorted(self._fired_sla_thresholds),
            "slaBreached": any(t >= 100 for t in self._fired_sla_thresholds),
        }

    def _next_sla_milestone(self) -> tuple[int, datetime] | None:
        start_dt = _parse_utc(self._sla_created_at)
        due_dt = _parse_utc(self._sla_due_at)
        if not start_dt or not due_dt or due_dt <= start_dt:
            return None
        total_sec = (due_dt - start_dt).total_seconds()
        for thr in sorted(self._sla_thresholds):
            if thr in self._fired_sla_thresholds:
                continue
            target = start_dt + timedelta(seconds=total_sec * (thr / 100.0))
            return thr, target
        return None

    def _compute_ready_tasks(
        self,
        tasks_by_code: dict[str, dict[str, Any]],
        preds: dict[str, list[str]],
    ) -> list[str]:
        ready = []
        for code in tasks_by_code:
            if self._task_states.get(code) != "PENDING_DEPS":
                continue
            if all(self._task_states.get(p) in ("COMPLETED", "SKIPPED") for p in preds.get(code, [])):
                ready.append(code)
        return ready

    @workflow.run
    async def run(self, inp: StartWorkflowInput) -> dict[str, Any]:
        template_tasks = inp.template_doc.get("tasks", [])
        edges = inp.template_doc.get("edges", [])
        tasks_by_code = {t["taskCode"]: t for t in template_tasks}
        preds: dict[str, list[str]] = {t["taskCode"]: [] for t in template_tasks}
        for e in edges:
            if e["to"] in preds and e["from"] in tasks_by_code:
                preds[e["to"]].append(e["from"])

        # Determine initial status (conditional skip for inactive tasks via rules-engine-service)
        use_rules_engine_activity = workflow.patched("rules-engine-activity-v1")
        cond_tasks = [
            {"taskCode": code, "predicate": tdef["activationCondition"]}
            for code, tdef in tasks_by_code.items()
            if tdef.get("activationCondition")
        ]
        activation_map: dict[str, bool] = {}
        if use_rules_engine_activity and cond_tasks:
            activation_map = await workflow.execute_activity(
                "evaluate_activation_conditions_activity",
                args=[cond_tasks, inp.routing_attributes, inp.tenant_id, inp.correlation_id],
                start_to_close_timeout=timedelta(seconds=20),
            )
        for code, tdef in tasks_by_code.items():
            cond = tdef.get("activationCondition")
            if cond and use_rules_engine_activity and not activation_map.get(code, True):
                self._task_states[code] = "SKIPPED"
            else:
                self._task_states[code] = "PENDING_DEPS"

        # Materialize relational projection in workflow_db via activity
        await workflow.execute_activity(
            "materialize_workflow_projection",
            args=[inp, self._task_states],
            start_to_close_timeout=timedelta(seconds=30),
        )

        # Unlock initial root tasks
        for code in self._compute_ready_tasks(tasks_by_code, preds):
            tdef = tasks_by_code[code]
            next_status = "WAITING_EXTERNAL" if tdef["taskType"] == "CLIENT_DOC_COLLECTION" else "READY"
            self._task_states[code] = next_status
            await workflow.execute_activity(
                "update_task_status_activity",
                args=[inp.request_id, code, next_status, inp.correlation_id, inp.actor_user_id],
                start_to_close_timeout=timedelta(seconds=20),
            )

        use_sla_timers = workflow.patched("sla-warning-timers-v1")
        if use_sla_timers and inp.sla_due_at:
            self._sla_due_at = inp.sla_due_at
            self._sla_created_at = inp.sla_created_at or workflow.now().isoformat()
            self._sla_calendar_code = inp.sla_calendar_code or "GLOBAL"
            self._sla_thresholds = sorted(
                {int(x) for x in (inp.sla_warning_thresholds or [75, 90, 100]) if 1 <= int(x) <= 100}
            )

        use_strict_four_eyes = workflow.patched("strict-four-eyes-v1")
        succs: dict[str, list[str]] = {t["taskCode"]: [] for t in template_tasks}
        for e in edges:
            if e["from"] in succs and e["to"] in tasks_by_code:
                succs[e["from"]].append(e["to"])

        # Durable event loop with SLA warning timers (75% / 90% / 100%)
        while not self._cancelled:
            if all(st in ("COMPLETED", "SKIPPED") for st in self._task_states.values()):
                break

            next_ms = self._next_sla_milestone() if use_sla_timers else None
            if next_ms is not None:
                thr, target_dt = next_ms
                remaining = (target_dt - workflow.now()).total_seconds()
                if remaining <= 0:
                    self._fired_sla_thresholds.add(thr)
                    await workflow.execute_activity(
                        "emit_sla_milestone_activity",
                        args=[
                            inp.request_id, inp.request_number, thr,
                            self._sla_due_at, self._sla_calendar_code,
                            inp.correlation_id, inp.actor_user_id,
                        ],
                        start_to_close_timeout=timedelta(seconds=20),
                    )
                    continue
                try:
                    await workflow.wait_condition(
                        lambda: len(self._pending_events) > 0 or self._cancelled,
                        timeout=timedelta(seconds=remaining),
                    )
                except TimeoutError:
                    self._fired_sla_thresholds.add(thr)
                    await workflow.execute_activity(
                        "emit_sla_milestone_activity",
                        args=[
                            inp.request_id, inp.request_number, thr,
                            self._sla_due_at, self._sla_calendar_code,
                            inp.correlation_id, inp.actor_user_id,
                        ],
                        start_to_close_timeout=timedelta(seconds=20),
                    )
                    continue
            else:
                await workflow.wait_condition(lambda: len(self._pending_events) > 0 or self._cancelled)
            while self._pending_events:
                action, payload = self._pending_events.pop(0)
                if action == "cancel":
                    self._cancelled = True
                    break

                if action == "doc_verified":
                    # Auto-complete CLIENT_DOC_COLLECTION tasks once required docs are verified
                    for code, tdef in tasks_by_code.items():
                        reqs = set(tdef.get("requiredDocumentTypes") or [])
                        if tdef["taskType"] == "CLIENT_DOC_COLLECTION" and reqs and reqs.issubset(self._doc_verified):
                            if self._task_states.get(code) in ("WAITING_EXTERNAL", "READY", "IN_PROGRESS"):
                                self._task_states[code] = "COMPLETED"
                                await workflow.execute_activity(
                                    "update_task_status_activity",
                                    args=[inp.request_id, code, "COMPLETED", inp.correlation_id, payload.get("actorUserId", inp.actor_user_id)],
                                    start_to_close_timeout=timedelta(seconds=20),
                                )
                elif action == "doc_rejected":
                    for code, tdef in tasks_by_code.items():
                        reqs = set(tdef.get("requiredDocumentTypes") or [])
                        if tdef["taskType"] == "CLIENT_DOC_COLLECTION" and payload.get("documentType") in reqs:
                            prev_state = self._task_states.get(code)
                            if use_strict_four_eyes and prev_state == "SKIPPED":
                                continue
                            self._task_states[code] = "WAITING_EXTERNAL"
                            await workflow.execute_activity(
                                "update_task_status_activity",
                                args=[inp.request_id, code, "WAITING_EXTERNAL", inp.correlation_id, payload.get("actorUserId", inp.actor_user_id)],
                                start_to_close_timeout=timedelta(seconds=20),
                            )
                            if use_strict_four_eyes and prev_state == "COMPLETED":
                                queue = list(succs.get(code, []))
                                seen: set[str] = set()
                                while queue:
                                    ds = queue.pop(0)
                                    if ds in seen:
                                        continue
                                    seen.add(ds)
                                    if self._task_states.get(ds) not in ("SKIPPED", "PENDING_DEPS"):
                                        self._task_states[ds] = "PENDING_DEPS"
                                        await workflow.execute_activity(
                                            "update_task_status_activity",
                                            args=[inp.request_id, ds, "PENDING_DEPS", inp.correlation_id, payload.get("actorUserId", inp.actor_user_id)],
                                            start_to_close_timeout=timedelta(seconds=20),
                                        )
                                    queue.extend(succs.get(ds, []))
                elif action in ("complete", "approve"):
                    code = payload.get("taskCode")
                    if code in self._task_states:
                        tdef = tasks_by_code[code]
                        if use_strict_four_eyes:
                            cur_state = self._task_states[code]
                            if tdef.get("taskType") == "FOUR_EYES_APPROVAL" and action != "approve":
                                continue
                            if tdef.get("taskType") != "FOUR_EYES_APPROVAL" and action == "approve":
                                continue
                            if cur_state not in ("READY", "IN_PROGRESS", "WAITING_EXTERNAL"):
                                continue
                        self._task_states[code] = "COMPLETED"
                elif action == "reject":
                    code = payload.get("taskCode")
                    if use_strict_four_eyes:
                        if code not in self._task_states:
                            continue
                        if tasks_by_code[code].get("taskType") != "FOUR_EYES_APPROVAL":
                            continue
                        if self._task_states[code] not in ("READY", "IN_PROGRESS"):
                            continue
                    reopen_code = payload.get("reopenTaskCode") or (tasks_by_code.get(code, {}).get("onRejectReopenTaskCode"))
                    if reopen_code and reopen_code in self._task_states:
                        if use_strict_four_eyes and (
                            reopen_code == code or self._task_states[reopen_code] == "SKIPPED"
                        ):
                            continue
                        tdef = tasks_by_code[reopen_code]
                        reopen_status = "WAITING_EXTERNAL" if tdef["taskType"] == "CLIENT_DOC_COLLECTION" else "READY"
                        self._task_states[reopen_code] = reopen_status
                        if code and code in self._task_states:
                            self._task_states[code] = "PENDING_DEPS"
                        await workflow.execute_activity(
                            "update_task_status_activity",
                            args=[inp.request_id, reopen_code, reopen_status, inp.correlation_id, payload.get("actorUserId", inp.actor_user_id)],
                            start_to_close_timeout=timedelta(seconds=20),
                        )

            # Unlock any newly satisfied downstream tasks
            for code in self._compute_ready_tasks(tasks_by_code, preds):
                tdef = tasks_by_code[code]
                next_status = "WAITING_EXTERNAL" if tdef["taskType"] == "CLIENT_DOC_COLLECTION" else "READY"
                self._task_states[code] = next_status
                await workflow.execute_activity(
                    "update_task_status_activity",
                    args=[inp.request_id, code, next_status, inp.correlation_id, inp.actor_user_id],
                    start_to_close_timeout=timedelta(seconds=20),
                )

        final_status = "CANCELLED" if self._cancelled else "COMPLETED"
        await workflow.execute_activity(
            "finalize_workflow_activity",
            args=[inp.request_id, final_status, inp.correlation_id, inp.actor_user_id],
            start_to_close_timeout=timedelta(seconds=20),
        )
        return {"requestId": inp.request_id, "finalStatus": final_status}
