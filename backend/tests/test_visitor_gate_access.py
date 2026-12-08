from datetime import datetime, timedelta, timezone
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.db.supabase import db_service
from app.main import app
from app.services.gemini import GeminiEngine
from app.services.visitor_access import VisitorDetails, issue_pass


DETAILS = {
    "visitor_name": "Test Guest",
    "visitor_cnic": "1234512345671",
    "vehicle_plate": "xyz-678",
    "validity_hours": 48,
}


class VisitorGateTests(TestCase):
    def test_pass_preserves_leading_zero_and_requested_duration(self):
        client = Mock()
        insert = client.table.return_value.insert
        insert.return_value.execute.return_value.data = [{"pass_code": "004821"}]
        resident = {"society_id": "society", "id": "resident"}
        with patch.object(db_service, "client", client), patch("app.services.visitor_access.randbelow", return_value=4821):
            pass_record = issue_pass(resident, VisitorDetails(**DETAILS))
        row = insert.call_args.args[0]
        self.assertEqual(pass_record["pass_code"], "004821")
        self.assertEqual(row["visitor_cnic"], "12345-1234567-1")
        self.assertEqual(row["vehicle_plate"], "XYZ-678")
        self.assertEqual(
            datetime.fromisoformat(row["valid_until"]) - datetime.fromisoformat(row["valid_from"]),
            timedelta(days=2),
        )

    def test_invalid_cnic_and_duration_are_rejected(self):
        for change in ({"visitor_cnic": "123"}, {"validity_hours": 169}, {"vehicle_plate": "???"},
                       {"validity_hours": 0}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                VisitorDetails(**{**DETAILS, **change})

    def test_gate_endpoints_require_authentication_and_camera_route_is_gone(self):
        client = TestClient(app)
        self.assertEqual(client.get("/api/v1/vehicles/logs").status_code, 401)
        self.assertEqual(client.post("/api/v1/visitor-passes/verify", json={"pass_code": "004821"}).status_code, 401)
        self.assertEqual(client.post("/api/v1/vehicles/camera-event", json={"vehicle_plate": "XYZ-678"}).status_code, 404)


class WhatsAppVisitorPassTests(IsolatedAsyncioTestCase):
    async def test_confirmation_uses_saved_details_and_claims_draft_once(self):
        engine = GeminiEngine()
        engine.redis = Mock()
        state = {}
        engine.redis.get.side_effect = state.get
        engine.redis.set.side_effect = lambda key, value, **_: state.__setitem__(key, value)
        engine.redis.eval.side_effect = lambda script, keys, args: (
            bool(state.pop(keys[0])) if state.get(keys[0]) == args[0] else 0
        )
        engine._generate = AsyncMock(side_effect=[
            {"action": "prepare_visitor_pass", **DETAILS},
            {"action": "issue_visitor_pass", "validity_hours": 1},
            {"action": "issue_visitor_pass"},
        ])
        resident = {"id": "resident", "society_id": "society", "name": "Host"}
        expiry = datetime.now(timezone.utc) + timedelta(days=2)
        with (
            patch.object(db_service, "client", None),
            patch("app.services.gemini.issue_pass", return_value={
                "pass_code": "004821", "valid_until": expiry.isoformat(),
            }) as issue,
        ):
            draft = await engine.process_resident_message(resident, "Test Guest, XYZ-678, 1234512345671, 2 days")
            self.assertEqual(draft["intent"], "visitor_pass_draft")
            self.assertNotIn(DETAILS["visitor_cnic"], draft["reply_text"])
            issue.assert_not_called()
            confirmed = await engine.process_resident_message(resident, "Yes")
            self.assertEqual(confirmed["pass_code"], "004821")
            self.assertEqual(issue.call_args.args[1].validity_hours, 48)
            repeated = await engine.process_resident_message(resident, "Yes")
            self.assertNotIn("pass_code", repeated)
            issue.assert_called_once()
