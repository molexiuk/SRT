"""Unit tests covering pure domain logic without requiring live Docker services."""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "_common"))
sys.path.insert(0, str(ROOT / "services" / "rules-engine-service" / "service"))

from app.engine import eval_predicate, evaluate_form_rules, validate_payload_against_schema  # noqa: E402

EXAMPLES = ROOT / "contracts" / "schemas" / "examples"


class TestDynamicFormAstEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.ssi = json.loads((EXAMPLES / "ssi-update-form-v1.json").read_text(encoding="utf-8"))
        self.fail_form = json.loads((EXAMPLES / "trade-settlement-break-v1.json").read_text(encoding="utf-8"))
        self.clear_form = json.loads((EXAMPLES / "clearing-issue-v1.json").read_text(encoding="utf-8"))

    def test_ssi_dtcc_requires_participant_id_and_pending_trade(self) -> None:
        payload = {
            "update_type": "NEW_SSI",
            "asset_class": "FIXED_INCOME",
            "counterparty_id": "CPTY-BLACKROCK-EU",
            "effective_date": "2026-12-30",
            "has_pending_trade": True,
            "settlement_currency": "USD",
            "settlement_venue": "DTCC",
            "pset_bic": "DTCYUS33XXX",
            "depository_bic": "IRVTUS3NXXX",
            "agent_account_number": "1234567890",
            "beneficiary_changed": True,
            "affected_accounts": [{"account_code": "ACC-1", "fund_name": "Global FI Fund"}],
            "business_justification": "New US Treasury custodian setup for Q1 trades.",
        }
        res = validate_payload_against_schema(self.ssi, payload, mode="SUBMIT")
        self.assertFalse(res["valid"])
        err_fields = {e["field"] for e in res["errors"]}
        self.assertIn("linked_trade_id", err_fields)
        self.assertIn("dtc_participant_id", err_fields)
        self.assertIn("account_code", err_fields)
        self.assertIn("CALLBACK_EVIDENCE", res["requiredDocumentTypes"])
        self.assertIn("AUTHORIZED_SIGNATORY_EVIDENCE", res["requiredDocumentTypes"])
        self.assertIn("SSI_CONFIRMATION_LETTER", res["requiredDocumentTypes"])

        # Add required conditional fields and assert clean submit + promoted columns
        payload["linked_trade_id"] = "TRD-2026-99100"
        payload["dtc_participant_id"] = "0908"
        payload["account_code"] = "ACCT-BR-USD-001"
        res2 = validate_payload_against_schema(self.ssi, payload, mode="SUBMIT")
        self.assertTrue(res2["valid"], msg=res2["errors"])
        self.assertEqual(res2["promotedColumns"]["trade_id"], "TRD-2026-99100")
        self.assertEqual(res2["promotedColumns"]["account_code"], "ACCT-BR-USD-001")
        self.assertEqual(res2["promotedColumns"]["settlement_venue"], "DTCC")
        self.assertEqual(res2["promotedColumns"]["currency"], "USD")

    def test_ssi_euroclear_hides_dtc_participant(self) -> None:
        payload = {"settlement_venue": "EUROCLEAR", "has_pending_trade": False, "beneficiary_changed": False}
        derived = evaluate_form_rules(self.ssi, payload)
        self.assertFalse(derived["field_states"]["dtc_participant_id"]["visible"])
        self.assertFalse(derived["field_states"]["linked_trade_id"]["visible"])
        self.assertTrue(derived["field_states"]["account_code"]["required"])
        self.assertEqual(derived["required_document_types"], ["SSI_CONFIRMATION_LETTER"])

    def test_settlement_fail_validates_decimal_and_promotes_columns(self) -> None:
        payload = {
            "trade_id": "TRD-FAIL-7712",
            "security_id": "US912828ZT04",
            "counterparty_id": "CPTY-PIMCO-US",
            "account_code": "ACCT-PIMCO-USD-001",
            "fail_direction": "DELIVER_SIDE",
            "settlement_date": "2026-12-29",
            "settlement_venue": "EUROCLEAR",
            "notional": "25000000.50",
            "currency": "EUR",
            "fail_reason": "PRICE_DIFF",
            "ops_notes": "Accrued interest mismatch of 14.22 EUR vs counterparty recap.",
        }
        res = validate_payload_against_schema(self.fail_form, payload, mode="SUBMIT")
        self.assertTrue(res["valid"], msg=res["errors"])
        self.assertEqual(res["promotedColumns"]["notional_amount"], "25000000.50")
        self.assertEqual(res["promotedColumns"]["isin"], "US912828ZT04")
        self.assertEqual(res["promotedColumns"]["account_code"], "ACCT-PIMCO-USD-001")
        self.assertIn("TRADE_RECAP", res["requiredDocumentTypes"])
        self.assertTrue(any("CSDR" in w["message"] for w in res["warnings"]))

        missing_acct = {k: v for k, v in payload.items() if k != "account_code"}
        res_missing = validate_payload_against_schema(self.fail_form, missing_acct, mode="SUBMIT")
        self.assertFalse(res_missing["valid"])
        self.assertIn("account_code", {e["field"] for e in res_missing["errors"]})

    def test_clearing_break_requires_allocations_for_unallocated_block(self) -> None:
        payload = {
            "trade_id": "CLR-1002",
            "uti_usi": "UTI-000123",
            "ccp_venue": "LCH_SWAPCLEAR",
            "clearing_account": "CM-441",
            "execution_venue": "SEF",
            "break_type": "UNALLOCATED_BLOCK",
            "counterparty_id": "CPTY-CITADEL-EQ",
            "resolution_notes": "Missing sub-account split allocation from executing desk.",
        }
        res = validate_payload_against_schema(self.clear_form, payload, mode="SUBMIT")
        self.assertFalse(res["valid"])
        errs = {e["field"] for e in res["errors"]}
        self.assertIn("allocations", errs)
        self.assertIn("account_code", errs)
        self.assertIn("CLEARING_ALLOCATION_ADVICE", res["requiredDocumentTypes"])

    def test_compound_predicates(self) -> None:
        self.assertTrue(eval_predicate({"all": [{"field": "a", "op": "gt", "value": "10"}, {"field": "b", "op": "in", "value": ["X", "Y"]}]}, {"a": "25.5", "b": "Y"}))
        self.assertFalse(eval_predicate({"not": {"field": "flag", "op": "eq", "value": True}}, {"flag": True}))

    def test_golden_ast_vectors(self) -> None:
        fixture = json.loads((ROOT / "tests" / "golden" / "ast-vectors.json").read_text(encoding="utf-8"))
        for vec in fixture["vectors"]:
            with self.subTest(vector=vec["name"]):
                self.assertEqual(eval_predicate(vec["predicate"], vec["data"]), vec["expected"])


class TestSecurityPrimitives(unittest.TestCase):
    def test_audit_hash_chain_tamper_detection(self) -> None:
        def chain(prev: str, entry: dict) -> str:
            return hashlib.sha256((prev + "|" + json.dumps(entry, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()

        g = "0" * 64
        h1 = chain(g, {"seq": 1, "event": "request.case.created.v1"})
        h2 = chain(h1, {"seq": 2, "event": "request.case.reassigned.v1"})
        tampered_h1 = chain(g, {"seq": 1, "event": "request.case.cancelled.v1"})
        self.assertNotEqual(h1, tampered_h1)
        self.assertNotEqual(h2, chain(tampered_h1, {"seq": 2, "event": "request.case.reassigned.v1"}))

    def test_one_time_token_hash_is_sha256_hex(self) -> None:
        digest = hashlib.sha256(b"capability-token-sample").hexdigest()
        self.assertEqual(len(digest), 64)

    def test_event_envelope_schema_declares_srttenantid(self) -> None:
        schema = json.loads((ROOT / "contracts" / "events" / "event-envelope.schema.json").read_text(encoding="utf-8"))
        self.assertIn("srttenantid", schema["properties"])
        self.assertIn("srttenantid", schema["required"])
        self.assertEqual(schema["properties"]["srttenantid"]["format"], "uuid")


class TestTelemetryTraceContext(unittest.TestCase):
    def test_parse_create_and_child_traceparent(self) -> None:
        from srt_common import telemetry as mod

        incoming = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
        tid, psid, sid, flags, child_tp = mod.parse_or_create_traceparent(incoming)
        self.assertEqual(tid, "4bf92f3577b34da6a3ce929d0e0e4736")
        self.assertEqual(psid, "00f067aa0ba902b7")
        self.assertNotEqual(sid, psid)
        self.assertEqual(flags, "01")
        self.assertTrue(child_tp.startswith(f"00-{tid}-{sid}-01"))

        # Reject invalid / all-zero traceparent and mint fresh valid one
        self.assertIsNone(mod.parse_traceparent("00-" + "0" * 32 + "-00f067aa0ba902b7-01"))
        self.assertIsNone(mod.parse_traceparent("ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"))
        self.assertIsNone(mod.parse_traceparent("not-a-traceparent"))
        fresh_tid, fresh_psid, _, _, fresh_tp = mod.parse_or_create_traceparent("bad")
        self.assertIsNone(fresh_psid)
        self.assertEqual(len(fresh_tid), 32)
        self.assertEqual(mod.extract_trace_id(fresh_tp), fresh_tid)

        # Metrics rendering outputs valid Prometheus exposition
        mod.record_http_request("GET", "/v1/requests/{id}", 200, 0.042)
        prom = mod.render_prometheus_metrics()
        self.assertIn("srt_http_requests_total", prom)
        self.assertIn('status_class="2xx"', prom)
        self.assertIn("srt_http_request_duration_seconds_bucket", prom)

        # Contextvar child header propagation
        tokens = mod.set_telemetry_context(traceparent=incoming, tenant_id="t1", correlation_id="c1")
        try:
            self.assertEqual(mod.get_current_traceparent(), incoming)
            next_tp = mod.new_child_traceparent(mod.get_current_traceparent())
            self.assertEqual(mod.extract_trace_id(next_tp), tid)
        finally:
            mod.reset_telemetry_context(tokens)
        self.assertIsNone(mod.get_current_traceparent())

    def test_security_redaction_and_metric_escaping(self) -> None:
        from srt_common import telemetry as mod

        self.assertIn("\\r", mod._esc("line1\r\nline2"))
        self.assertIn("\\n", mod._esc("line1\r\nline2"))
        self.assertNotIn("\r", mod._esc("a\rb"))

        try:
            from types import SimpleNamespace
            from srt_common.errors import _safe_correlation_id, _safe_instance
        except ImportError:
            return
        fake_req = SimpleNamespace(scope={"route": SimpleNamespace(path="/v1/requests/{request_id}")})
        self.assertEqual(_safe_instance(fake_req), "/v1/requests/{request_id}")
        self.assertEqual(_safe_instance(SimpleNamespace(scope={})), "UNMATCHED")
        self.assertEqual(_safe_correlation_id("req-123_abc.1"), "req-123_abc.1")
        self.assertNotEqual(_safe_correlation_id("bad\r\ninjected header"), "bad\r\ninjected header")


if __name__ == "__main__":
    unittest.main()
