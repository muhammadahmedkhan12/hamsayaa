import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from app.api.v1.endpoints.whatsapp import process_inbound_message, whatsapp_service
from app.db.supabase import db_service
from app.services.gemini import gemini_engine


class ComplaintBookingTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.resident = {
            "id": "resident",
            "society_id": "society",
            "phone_number": "+923001234567",
            "name": "Resident",
        }
        self.options = [
            {"id": "first", "name": "Adeel", "role": "Plumber", "shift": "Morning"},
            {"id": "second", "name": "Bilal", "role": "Plumbing Specialist"},
        ]
        self.draft = {
            "id": "draft", "society_id": "society", "service_role": "plumbing",
            "resident_availability": None, "technician_options": [],
        }
        self.drafts = MagicMock()
        self.draft_read = self.drafts.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute
        self.draft_read.return_value.data = []
        self.drafts.upsert.return_value.execute.return_value.data = [self.draft]
        self.employees = MagicMock()
        self.directory = self.employees.select.return_value.eq.return_value.eq.return_value
        self.directory.order.return_value.order.return_value.range.return_value.execute.return_value.data = self.options
        self.client = MagicMock()
        self.client.table.side_effect = lambda name: {
            "complaint_drafts": self.drafts, "employees": self.employees,
        }.get(name, MagicMock())
        self.gemini = MagicMock()
        self.send = AsyncMock(return_value={"status": "simulated"})
        for target, name, value in (
            (db_service, "client", self.client),
            (db_service, "get_resident_by_phone", MagicMock(return_value=self.resident)),
            (db_service, "get_polls", MagicMock(return_value=[])),
            (db_service, "get_amenities", MagicMock(return_value=[])),
            (gemini_engine, "client", self.gemini),
            (gemini_engine, "redis", None),
            (whatsapp_service, "send_text_message", self.send),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def model_says(self, **data):
        self.gemini.models.generate_content.return_value = SimpleNamespace(text=json.dumps(data))

    async def inbound(self, text):
        await process_inbound_message("message-id", self.resident["phone_number"], "text", text, None)
        return self.send.await_args.args[1]

    async def test_whatsapp_asks_availability_and_books_selected_plumber(self):
        self.model_says(action="create_complaint", complaint_category="Water & Plumbing")
        self.assertIn("When will you be available", await self.inbound("My tap is leaking"))
        self.assertEqual(self.drafts.upsert.call_args.args[0]["service_role"], "plumbing")
        self.client.rpc.assert_not_called()

        self.draft_read.return_value.data = [self.draft]
        self.model_says(action="complaint_availability", resident_availability="Tonight at 7")
        self.assertIn("When will you be available", await self.inbound("Yes"))
        self.drafts.update.assert_not_called()

        availability = "Tomorrow from 4 to 6 pm"
        scheduled = dict(self.draft, resident_availability=availability, technician_options=self.options)
        self.drafts.update.return_value.eq.return_value.is_.return_value.execute.return_value.data = [scheduled]
        self.model_says(action="complaint_availability", resident_availability=availability)
        choices = await self.inbound(availability)
        self.assertIn("1. Adeel", choices)
        self.assertIn("2. Bilal", choices)
        self.employees.select.return_value.eq.assert_called_once_with("society_id", "society")
        self.employees.select.return_value.eq.return_value.eq.assert_called_once_with("service_role", "plumbing")
        self.client.rpc.assert_not_called()

        self.draft_read.return_value.data = [scheduled]
        self.assertIn("choose a number", await self.inbound("3"))
        self.client.rpc.assert_not_called()
        self.client.rpc.return_value.execute.return_value.data = [{
            "ticket_number": "TCK-1234567890ABCDEF",
            "technician_name": "Bilal",
            "resident_availability": availability,
        }]
        confirmation = await self.inbound("2")
        self.assertIn("TCK-1234567890ABCDEF", confirmation)
        self.assertIn("Bilal", confirmation)
        self.assertIn(availability, confirmation)
        self.client.rpc.assert_called_once_with("finalize_complaint_booking", {
            "p_draft_id": "draft", "p_resident_id": "resident",
            "p_society_id": "society", "p_technician_id": "second",
        })

    async def test_photo_starts_booking_without_creating_ticket(self):
        self.model_says(
            image_type="maintenance_issue", complaint_category="Water & Plumbing",
            description="Water leaking from a tap",
        )
        with patch.object(db_service, "upload_image", return_value="https://example.invalid/photo.jpg"):
            reply = await gemini_engine.process_image_message(self.resident, b"photo bytes")
        self.assertIn("When will you be available", reply["reply_text"])
        self.assertEqual(self.drafts.upsert.call_args.args[0]["photo_url"], "https://example.invalid/photo.jpg")
        self.assertNotIn("ticket_number", reply)
        self.client.rpc.assert_not_called()

    async def test_voice_starts_the_same_booking_with_original_audio(self):
        self.gemini.models.generate_content.side_effect = [
            SimpleNamespace(text=json.dumps({"spoken_language": "en", "transcript": "My tap is leaking"})),
            SimpleNamespace(text=json.dumps({
                "action": "create_complaint", "complaint_category": "Water & Plumbing",
            })),
        ]
        with patch.object(db_service, "upload_voice_note", return_value="https://example.invalid/voice.ogg"):
            reply = await gemini_engine.transcribe_and_process_audio(self.resident, b"audio bytes")
        self.assertIn("When will you be available", reply["reply_text"])
        self.assertEqual(self.drafts.upsert.call_args.args[0]["photo_url"], "https://example.invalid/voice.ogg")
        self.assertNotIn("ticket_number", reply)
        self.client.rpc.assert_not_called()

    async def test_empty_directory_keeps_draft_open(self):
        availability = "Tomorrow after 4 pm"
        scheduled = dict(self.draft, resident_availability=availability)
        self.draft_read.return_value.data = [self.draft]
        self.directory.order.return_value.order.return_value.range.return_value.execute.return_value.data = []
        self.drafts.update.return_value.eq.return_value.is_.return_value.execute.return_value.data = [scheduled]
        self.model_says(action="complaint_availability", resident_availability=availability)
        self.assertIn("There is no plumber", await self.inbound(availability))
        self.client.rpc.assert_not_called()
