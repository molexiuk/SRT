"""Database engine, session factory, schema DDL, and idempotent seeding for catalog-config-service."""

from __future__ import annotations

import json
import pathlib
import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations
from srt_common.pdp_client import EntitlementClient

from app.config import DATABASE_URL, EXAMPLES_DIR, PDP_URL
from app.seed import (
    ORG_BO_CLEARING,
    ORG_BO_FAILS,
    ORG_BO_SSI,
    Q_CLEARING_AMER,
    Q_FAILS_AMER,
    Q_FAILS_EMEA,
    Q_SSI_AMER,
    Q_SSI_EMEA,
    SLA_FAIL,
    SLA_SSI,
    TEAM_BO_CLEARING,
    TEAM_BO_FAILS,
    TEAM_BO_SSI,
    VER_FORM_CLEAR,
    VER_FORM_FAIL,
    VER_FORM_SSI,
    VER_WF_CLEAR,
    VER_WF_FAIL,
    VER_WF_SSI,
    WF_CLEAR_TEMPLATE,
    WF_FAIL_TEMPLATE,
    WF_SSI_TEMPLATE,
)
from app.validators import sha256_json

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
pdp = EntitlementClient(PDP_URL)


async def init_and_seed(session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)

    ssi_form = json.loads((EXAMPLES_DIR / "ssi-update-form-v1.json").read_text(encoding="utf-8"))
    fail_form = json.loads((EXAMPLES_DIR / "trade-settlement-break-v1.json").read_text(encoding="utf-8"))
    clear_form = json.loads((EXAMPLES_DIR / "clearing-issue-v1.json").read_text(encoding="utf-8"))

    rtypes = [
        ("CM.SSI_UPDATE", ssi_form["title"], ssi_form["description"], ssi_form["assetClassCode"], VER_FORM_SSI, VER_WF_SSI, "8 hrs (4 hrs Critical)"),
        ("CM.SETTLEMENT_FAIL", fail_form["title"], fail_form["description"], fail_form["assetClassCode"], VER_FORM_FAIL, VER_WF_FAIL, "4 hrs (2 hrs Critical)"),
        ("CM.CLEARING_BREAK", clear_form["title"], clear_form["description"], clear_form["assetClassCode"], VER_FORM_CLEAR, VER_WF_CLEAR, "3 hrs (1 hr Critical)"),
    ]
    for code, title, desc, aclass, fvid, wvid, sla_lbl in rtypes:
        await session.execute(
            text(
                "INSERT INTO request_types (code, title, description, asset_class_code, active_form_schema_version_id, active_workflow_template_ver_id, default_sla_label) "
                "VALUES (:code, :title, :desc, :aclass, :fvid, :wvid, :sla_lbl) ON CONFLICT (tenant_id, code) DO NOTHING"
            ),
            {"code": code, "title": title, "desc": desc, "aclass": aclass, "fvid": fvid, "wvid": wvid, "sla_lbl": sla_lbl},
        )

    for vid, code, doc in [
        (VER_FORM_SSI, "CM.SSI_UPDATE", ssi_form),
        (VER_FORM_FAIL, "CM.SETTLEMENT_FAIL", fail_form),
        (VER_FORM_CLEAR, "CM.CLEARING_BREAK", clear_form),
    ]:
        await session.execute(
            text(
                "INSERT INTO form_schema_versions (id, request_type_code, version_number, status, schema_document, checksum_sha256) "
                "VALUES (:id, :code, 1, 'PUBLISHED', CAST(:doc AS JSONB), :sha) "
                "ON CONFLICT (id) DO UPDATE SET schema_document = EXCLUDED.schema_document, checksum_sha256 = EXCLUDED.checksum_sha256"
            ),
            {"id": vid, "code": code, "doc": json.dumps(doc), "sha": sha256_json(doc)},
        )

    for vid, code, doc in [
        (VER_WF_SSI, "CM.SSI_UPDATE", WF_SSI_TEMPLATE),
        (VER_WF_FAIL, "CM.SETTLEMENT_FAIL", WF_FAIL_TEMPLATE),
        (VER_WF_CLEAR, "CM.CLEARING_BREAK", WF_CLEAR_TEMPLATE),
    ]:
        await session.execute(
            text(
                "INSERT INTO workflow_template_versions (id, request_type_code, version_number, status, template_document, checksum_sha256) "
                "VALUES (:id, :code, 1, 'PUBLISHED', CAST(:doc AS JSONB), :sha) ON CONFLICT (id) DO NOTHING"
            ),
            {"id": vid, "code": code, "doc": json.dumps(doc), "sha": sha256_json(doc)},
        )

    sla_ssi_targets = {"LOW": {"slaHours": 24, "olaHours": 8}, "MEDIUM": {"slaHours": 12, "olaHours": 6}, "HIGH": {"slaHours": 8, "olaHours": 4}, "CRITICAL": {"slaHours": 4, "olaHours": 2}}
    sla_fail_targets = {"LOW": {"slaHours": 12, "olaHours": 4}, "MEDIUM": {"slaHours": 8, "olaHours": 3}, "HIGH": {"slaHours": 4, "olaHours": 2}, "CRITICAL": {"slaHours": 2, "olaHours": 1}}
    for sid, code, cal, targets in [(SLA_SSI, "SLA_SSI_STD", "TARGET2", sla_ssi_targets), (SLA_FAIL, "SLA_FAIL_FAST", "US_SIFMA", sla_fail_targets)]:
        await session.execute(
            text(
                "INSERT INTO sla_policies (id, code, business_calendar_code, priority_targets_json) "
                "VALUES (:id, :code, :cal, CAST(:targets AS JSONB)) ON CONFLICT (id) DO NOTHING"
            ),
            {"id": sid, "code": code, "cal": cal, "targets": json.dumps(targets)},
        )

    rules = [
        ("90000000-0000-4000-8000-000000000001", "CM.SSI_UPDATE", 10, False, {"field": "settlement_venue", "op": "in", "value": ["DTCC", "FEDWIRE"]}, Q_SSI_AMER, TEAM_BO_SSI, ORG_BO_SSI, "ACCEPT_REQUIRED", SLA_SSI, "US/DTCC/Fedwire SSI routed to AMER Equities SSI queue"),
        ("90000000-0000-4000-8000-000000000002", "CM.SSI_UPDATE", 99, True, {}, Q_SSI_EMEA, TEAM_BO_SSI, ORG_BO_SSI, "DIRECT", SLA_SSI, "Default EMEA Fixed Income SSI queue"),
        ("90000000-0000-4000-8000-000000000010", "CM.SETTLEMENT_FAIL", 10, False, {"field": "settlement_venue", "op": "in", "value": ["DTCC", "FEDWIRE"]}, Q_FAILS_AMER, TEAM_BO_FAILS, ORG_BO_FAILS, "ACCEPT_REQUIRED", SLA_FAIL, "US T+1 settlement venue routed to AMER Fails queue"),
        ("90000000-0000-4000-8000-000000000011", "CM.SETTLEMENT_FAIL", 99, True, {}, Q_FAILS_EMEA, TEAM_BO_FAILS, ORG_BO_FAILS, "DIRECT", SLA_FAIL, "Default EMEA Trade Settlement Fails queue"),
        ("90000000-0000-4000-8000-000000000020", "CM.CLEARING_BREAK", 99, True, {}, Q_CLEARING_AMER, TEAM_BO_CLEARING, ORG_BO_CLEARING, "DIRECT", SLA_FAIL, "Default CCP Clearing queue"),
    ]
    for rid, rcode, prio, catchall, cond, qid, tid, oid, amode, sid, expl in rules:
        await session.execute(
            text(
                "INSERT INTO routing_rules (id, request_type_code, priority_order, is_catch_all, condition_ast, target_queue_id, target_team_id, target_org_id, acceptance_mode, sla_policy_id, explanation) "
                "VALUES (:id, :rcode, :prio, :catchall, CAST(:cond AS JSONB), :qid, :tid, :oid, :amode, :sid, :expl) ON CONFLICT (id) DO NOTHING"
            ),
            {"id": rid, "rcode": rcode, "prio": prio, "catchall": catchall, "cond": json.dumps(cond), "qid": qid, "tid": tid, "oid": oid, "amode": amode, "sid": sid, "expl": expl},
        )

    seed_calendars = [
        ("GLOBAL", "Global 24x5 (UTC)", "UTC", [1, 2, 3, 4, 5], 0, 24),
        ("TARGET2", "TARGET2 (EUR / Frankfurt)", "Europe/Berlin", [1, 2, 3, 4, 5], 8, 18),
        ("US_SIFMA", "US SIFMA (USD / New York)", "America/New_York", [1, 2, 3, 4, 5], 8, 17),
    ]
    for code, name, tz, wdays, oh, ch in seed_calendars:
        await session.execute(
            text(
                "INSERT INTO business_calendars (code, name, timezone, work_days, open_hour, close_hour, active) "
                "VALUES (:c, :n, :tz, CAST(:wd AS INTEGER[]), :oh, :ch, TRUE) ON CONFLICT (tenant_id, code) DO NOTHING"
            ),
            {"c": code, "n": name, "tz": tz, "wd": wdays, "oh": oh, "ch": ch},
        )
    # Fix non-IANA alias from earlier seed so TARGET2 uses DST-aware Europe/Berlin
    await session.execute(
        text("UPDATE business_calendars SET timezone = 'Europe/Berlin' WHERE code = 'TARGET2' AND timezone = 'Europe/Frankfurt'")
    )

    seed_holidays = [
        # TARGET2 2026 & 2027
        ("TARGET2", "2026-01-01", "New Year's Day"),
        ("TARGET2", "2026-04-03", "Good Friday"),
        ("TARGET2", "2026-04-06", "Easter Monday"),
        ("TARGET2", "2026-05-01", "Labour Day"),
        ("TARGET2", "2026-12-25", "Christmas Day"),
        ("TARGET2", "2026-12-26", "Christmas Holiday"),
        ("TARGET2", "2027-01-01", "New Year's Day"),
        ("TARGET2", "2027-03-26", "Good Friday"),
        ("TARGET2", "2027-03-29", "Easter Monday"),
        ("TARGET2", "2027-05-01", "Labour Day"),
        ("TARGET2", "2027-12-25", "Christmas Day"),
        ("TARGET2", "2027-12-26", "Christmas Holiday"),
        # US_SIFMA 2026 & 2027
        ("US_SIFMA", "2026-01-01", "New Year's Day"),
        ("US_SIFMA", "2026-01-19", "Martin Luther King Jr. Day"),
        ("US_SIFMA", "2026-02-16", "Presidents' Day"),
        ("US_SIFMA", "2026-04-03", "Good Friday"),
        ("US_SIFMA", "2026-05-25", "Memorial Day"),
        ("US_SIFMA", "2026-06-19", "Juneteenth"),
        ("US_SIFMA", "2026-07-03", "Independence Day (Observed)"),
        ("US_SIFMA", "2026-09-07", "Labor Day"),
        ("US_SIFMA", "2026-10-12", "Columbus Day"),
        ("US_SIFMA", "2026-11-11", "Veterans Day"),
        ("US_SIFMA", "2026-11-26", "Thanksgiving Day"),
        ("US_SIFMA", "2026-12-25", "Christmas Day"),
        ("US_SIFMA", "2027-01-01", "New Year's Day"),
        ("US_SIFMA", "2027-01-18", "Martin Luther King Jr. Day"),
        ("US_SIFMA", "2027-02-15", "Presidents' Day"),
        ("US_SIFMA", "2027-03-26", "Good Friday"),
        ("US_SIFMA", "2027-05-31", "Memorial Day"),
        ("US_SIFMA", "2027-06-18", "Juneteenth (Observed)"),
        ("US_SIFMA", "2027-07-05", "Independence Day (Observed)"),
        ("US_SIFMA", "2027-09-06", "Labor Day"),
        ("US_SIFMA", "2027-10-11", "Columbus Day"),
        ("US_SIFMA", "2027-11-11", "Veterans Day"),
        ("US_SIFMA", "2027-11-25", "Thanksgiving Day"),
        ("US_SIFMA", "2027-12-24", "Christmas Day (Observed)"),
    ]
    for cal_code, iso_date, label in seed_holidays:
        hid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"srt-holiday:{cal_code}:{iso_date}"))
        await session.execute(
            text(
                "INSERT INTO business_calendar_holidays (id, calendar_code, holiday_date, label) "
                "VALUES (:id, :c, :d, :lbl) ON CONFLICT (tenant_id, calendar_code, holiday_date) DO NOTHING"
            ),
            {"id": hid, "c": cal_code, "d": date.fromisoformat(iso_date), "lbl": label},
        )
    await session.commit()
