import asyncio
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.db.supabase import db_service
from app.main import app
from app.services.gate_chat import gate_message, gate_selection, gate_text
from app.services.whatsapp_choices import read_selection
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

    def test_verify_walk_in_with_bootstrap_admin_is_society_scoped(self):
        from app.api.v1.endpoints.residents import DEFAULT_SOCIETY_ID

        now = datetime.now(timezone.utc)
        row = {
            "id": "test-pass", "society_id": DEFAULT_SOCIETY_ID, "pass_code": "004821",
            "visitor_name": "Test Guest", "visitor_cnic": "Ending 1234", "vehicle_plate": None,
            "revoked_at": None, "valid_from": (now - timedelta(minutes=1)).isoformat(),
            "valid_until": (now + timedelta(hours=1)).isoformat(),
        }
        query = Mock()
        filters = {}
        query.select.return_value = query
        query.eq.side_effect = lambda key, value: filters.update({key: value}) or query
        query.order.return_value = query
        query.limit.return_value = query

        def execute():
            self.assertEqual(set(filters), {"society_id", "pass_code"})
            matches = all(row[key] == value for key, value in filters.items())
            filters.clear()
            return Mock(data=[row] if matches else [])

        query.execute.side_effect = execute
        admin = db_service._fallback_admins[0]
        client = TestClient(app)
        with (
            patch.object(db_service, "_has_admins_table", False),
            patch.object(db_service, "client", Mock(table=Mock(return_value=query))),
            patch("app.api.v1.endpoints.auth.decode_access_token", return_value={"sub": admin["id"]}),
        ):
            def verify(code, expected):
                response = client.post(
                    "/api/v1/visitor-passes/verify", json={"pass_code": code},
                    headers={"Authorization": "Bearer test"},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["status"], expected)
                self.assertEqual("pass_details" in response.json(), expected == "valid")

            verify("004821", "valid")
            verify("004822", "invalid")
            with patch.dict(row, society_id="other-society"):
                verify("004821", "invalid")
            with patch.dict(row, revoked_at=now.isoformat()):
                verify("004821", "cancelled")
            with patch.dict(row, valid_until=now.isoformat()):
                verify("004821", "expired")

    def test_new_gate_admin_inherits_authenticated_society(self):
        from app.api.v1.endpoints.auth import create_admin, AdminCreateRequest

        body = AdminCreateRequest(name="Test Admin", email="test@example.com", password="test-only")
        with (
            patch("app.api.v1.endpoints.auth._get_current_admin", return_value={"society_id": "sample"}),
            patch("app.api.v1.endpoints.auth.hash_password", return_value="test"),
            patch.object(db_service, "get_admin_by_email", return_value=None),
            patch.object(db_service, "create_admin", side_effect=lambda data: data),
        ):
            result = asyncio.run(create_admin(body, Mock()))
            self.assertEqual(result["admin"]["society_id"], "sample")

    def test_gate_endpoints_require_authentication_and_camera_route_is_gone(self):
        client = TestClient(app)
        self.assertEqual(client.get("/api/v1/vehicles/logs").status_code, 401)
        self.assertEqual(client.post("/api/v1/visitor-passes/verify", json={"pass_code": "004821"}).status_code, 401)
        self.assertEqual(client.post("/api/v1/vehicles/camera-event", json={"vehicle_plate": "XYZ-678"}).status_code, 404)


class WhatsAppVisitorPassTests(TestCase):
    resident = {"id": "resident", "society_id": "society"}

    def setUp(self):
        self.redis = Mock()
        self.state = {}
        self.redis.get.side_effect = self.state.get

        def set_new(key, value, **kwargs):
            if key in self.state:
                return False
            self.state[key] = value
            return True

        def update(script, keys, args):
            key = keys[0]
            if self.state.get(key) != args[0]:
                return 0
            if args[1]:
                self.state[key] = args[1]
            else:
                del self.state[key]
            return 1

        self.redis.set.side_effect = set_new
        self.redis.eval.side_effect = update

    def text(self, content):
        return gate_text(self.redis, self.resident, content)

    def option(self, result, title):
        interactive = result["interactive"]
        payload = interactive["action"]
        options = ([button["reply"] for button in payload["buttons"]] if interactive["type"] == "button"
                   else payload["sections"][0]["rows"])
        return next(option["id"] for option in options if option["title"] == title)

    def tap(self, token):
        action, args = read_selection(self.resident["id"], token)
        return gate_selection(self.redis, self.resident, action, args)

    def test_vehicle_path_rejects_full_cnic_and_confirms_once(self):
        prompt = self.text("Request a pass")["reply_text"]
        for label in ("Name:", "CNIC:", "Vehicle registration or walk-in:", "Validity:"):
            self.assertIn(label, prompt)
        retry = self.text("Name: Test Guest; CNIC: 12345-1234567-1; Arrival: xyz-678; Validity: 2 days")
        self.assertIn("only the last 4", retry["reply_text"])
        self.assertNotIn("12345", str(self.state))
        review = self.text("Name: Test Guest; CNIC: 5671; Vehicle registration or walk-in: xyz-678; Validity: 2 days")
        self.assertIn("5671", review["reply_text"])
        self.assertIn("XYZ-678", review["reply_text"])
        confirm = self.option(review, "Confirm pass")
        with patch("app.services.gate_chat.issue_pass", return_value={
            "pass_code": "004821", "valid_until": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        }) as issue:
            self.assertEqual(self.tap(confirm)["pass_code"], "004821")
            self.assertIn("expired", self.tap(confirm)["reply_text"])
            issue.assert_called_once()
            details = issue.call_args.args[1]
            self.assertEqual(details.visitor_cnic, "Ending 5671")
            self.assertEqual(details.validity_hours, 48)
            self.assertEqual(details.vehicle_plate, "XYZ-678")

    def test_walk_in_details_can_be_corrected_before_confirmation(self):
        self.text("Request a pass")
        first = self.text("Walk In Guest\n9876\nWalk-in\n4 hours")
        stale = self.option(first, "Confirm pass")
        review = self.text("Validity: 25 hours; Arrival: Walk-in; CNIC last 4: 9876; Name: Walk In Guest")
        self.assertIn("Walk-in", review["reply_text"])
        self.assertIn("25 hours", review["reply_text"])
        self.assertIn("expired", self.tap(stale)["reply_text"])
        self.assertIn("cancelled", self.text("Cancel")["reply_text"])


    def test_natural_message_saves_partial_details_and_buttons_complete_pass(self):
        generate = AsyncMock(return_value={"visitor_name": "Ali Khan", "cnic_last4": "0042"})
        prompt = asyncio.run(gate_message(self.redis, self.resident, "Ali Khan aa rahe hain, CNIC ends in 0042", generate, opening=True))
        self.assertIn("I saved the details", prompt["reply_text"])
        self.assertNotIn("full name", prompt["reply_text"])
        validity = self.tap(self.option(prompt, "Walk-in"))
        review = self.tap(self.option(validity, "2 days"))
        self.assertIn("Ali Khan", review["reply_text"])
        self.assertIn("0042", review["reply_text"])
        self.assertIn("2 days", review["reply_text"])
        self.assertIn("Edit details", str(review["interactive"]))
        generate.assert_awaited_once()

    def test_correction_invalidates_old_confirmation_and_rejects_invented_details(self):
        self.text("Request a pass")
        review = self.text("Ali Khan\n0042\nWalk-in\n4 hours")
        old = self.option(review, "Confirm pass")
        self.tap(self.option(review, "Edit details"))
        generate = AsyncMock(return_value={
            "visitor_name": "Made Up", "cnic_last4": "9876", "validity_text": "two days", "validity_hours": 48,
        })
        corrected = asyncio.run(gate_message(self.redis, self.resident, "Actually keep it valid for two days", generate))
        self.assertIn("Ali Khan", corrected["reply_text"])
        self.assertIn("0042", corrected["reply_text"])
        self.assertIn("2 days", corrected["reply_text"])
        self.assertIn("expired", self.tap(old)["reply_text"])

    def test_unrelated_request_falls_through_and_full_cnic_never_goes_to_model(self):
        self.text("Request a pass")
        generate = AsyncMock(return_value={"unrelated": True})
        self.assertIsNone(asyncio.run(gate_message(self.redis, self.resident, "My kitchen is on fire", generate)))
        warning = asyncio.run(gate_message(self.redis, self.resident, "CNIC 12345-1234567-1", generate))
        self.assertIn("only the last 4", warning["reply_text"])
        generate.assert_awaited_once()
