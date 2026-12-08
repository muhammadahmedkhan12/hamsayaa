import hashlib
import hmac
import json
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient

from app.api.v1.endpoints import whatsapp
from app.core.config import settings
from app.main import app
from app.services.complaint_booking import complaint_booking
from app.services.whatsapp_choices import read_selection, selection_id


class WhatsAppInteractionsTests(TestCase):
    def test_selection_binds_resident_payload_and_expiry(self):
        with patch("app.services.whatsapp_choices.time.time", return_value=1000):
            token = selection_id("resident", "technician", "draft", "staff")
            self.assertEqual(read_selection("resident", token), ("technician", ["draft", "staff"]))
            self.assertIsNone(read_selection("other", token))
            self.assertIsNone(read_selection("resident", token.replace("staff", "tampered")))
        with patch("app.services.whatsapp_choices.time.time", return_value=2201):
            self.assertIsNone(read_selection("resident", token))

    def test_technician_picker_pages_directory_and_uses_stable_ids(self):
        draft = {
            "id": "draft", "resident_id": "resident", "service_role": "plumbing",
            "resident_availability": "Tomorrow", "technician_options": [
                {"id": f"staff-{i}", "name": f"Plumber {i}", "role": "Plumber", "shift": "Morning"}
                for i in range(14)
            ],
        }
        result = complaint_booking.prompt(draft)
        rows = result["interactive"]["action"]["sections"][0]["rows"]
        self.assertEqual(len(rows), 9)
        self.assertEqual(read_selection("resident", rows[0]["id"]), ("technician", ["draft", "staff-0"]))
        self.assertEqual(read_selection("resident", rows[-1]["id"]), ("technicians", ["draft", "1"]))

    def test_signed_webhook_dispatches_tap_and_flow_without_gemini(self):
        resident = {"id": "resident", "society_id": "society", "name": "Resident"}
        secret = "test-secret"
        with (
            patch.object(settings, "WHATSAPP_APP_SECRET", secret),
            patch.object(whatsapp.db_service, "client", Mock()),
            patch.object(whatsapp.db_service, "get_resident_by_phone", return_value=resident),
            patch.object(whatsapp.complaint_booking, "handle_tap", return_value={"reply_text": "Picked"}) as tap,
            patch.object(whatsapp.gemini_engine, "handle_gate_interaction", return_value={"reply_text": "Review"}) as gate,
            patch.object(whatsapp.gemini_engine, "process_resident_message", new_callable=AsyncMock) as gemini,
            patch.object(whatsapp.whatsapp_service, "send_text_message", new_callable=AsyncMock,
                         return_value={"status": "simulated"}),
        ):
            fields = {"flow_token": selection_id("resident", "gate_form"), "visitor_name": "Guest"}
            for index, (kind, value) in enumerate([
                ("list_reply", {"id": selection_id("resident", "technician", "draft", "staff")}),
                ("nfm_reply", {"response_json": json.dumps(fields)}),
            ]):
                message = {"id": f"test-tap-{id(self)}-{index}", "from": "923001112233", "type": "interactive",
                           "interactive": {"type": kind, kind: value}}
                body = json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()
                url = "/api/v1/whatsapp/webhook"
                client = TestClient(app)
                self.assertEqual(client.post(url, content=body).status_code, 403)
                signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
                response = client.post(url, content=body, headers={"X-Hub-Signature-256": f"sha256={signature}"})
                self.assertEqual(response.json()["status"], "accepted")
            tap.assert_called_once_with(resident, "technician", ["draft", "staff"])
            gate.assert_called_once_with(resident, "gate_form", [], fields)
            gemini.assert_not_called()
