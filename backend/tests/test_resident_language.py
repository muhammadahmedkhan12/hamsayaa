from unittest import TestCase
from unittest.mock import Mock, patch

from app.services.gate_chat import DETAILS_PROMPT, _parse_details, _prompt, _issue
from app.services.resident_actions import resident_menu
from app.services.resident_language import detect, localize, render, _preference
from app.services.whatsapp_choices import read_selection, choices


class ResidentLanguageTests(TestCase):
    def test_language_switch_and_voice(self):
        self.assertEqual(detect("پاس چاہیے"), "ur")
        self.assertEqual(detect("مجھے پاس چاہیے", voice=True), "roman")
        self.assertEqual(detect("mujhe pass chahiye", "ur", voice=True), "ur")
        self.assertEqual(detect("mujhe pass chahiye", "ur"), "roman")
        self.assertEqual(detect("How much do I owe?", "roman"), "en")
        for short in ("1", "0042", "Ali Khan", "ABC-123", ""):
            self.assertEqual(detect(short, "ur"), "ur")

    def test_preference_survives_taps_and_restart(self):
        from app.services.resident_language import _cache
        redis = Mock()
        store = {}
        redis.get.side_effect = store.get
        redis.set.side_effect = store.__setitem__
        self.assertEqual(_preference(redis, "+1234", "اردو", False), "ur")
        _cache.cache_clear()
        self.assertEqual(_preference(redis, "1234", "", False), "ur")
        self.assertEqual(_preference(redis, "4321", "", False), "en")
        self.assertEqual(_preference(redis, "1234", "English", False), "en")
        redis.get.side_effect = RuntimeError()
        self.assertEqual(_preference(redis, "1234", "Roman Urdu", False), "roman")
        self.assertEqual(_preference(redis, "1234", "", False), "roman")

    def test_menu_preserves_signatures_and_original(self):
        menu = resident_menu({"id": "demo"})
        for lang, title in (("ur", "مہمان کا پاس"), ("roman", "Mehman ka pass"), ("en", "Visitor pass")):
            action = localize(menu, lang)["interactive"]["action"]
            row = action["sections"][0]["rows"][0]
            self.assertEqual(row["title"], title)
            self.assertEqual(read_selection("demo", row["id"]), ("gate_menu", []))
            self.assertIsNone(read_selection("another", row["id"]))

    def test_gate_examples_and_confirmation(self):
        for lang in ("ur", "roman"):
            example = render(DETAILS_PROMPT, lang).split("\n\n")[-1]
            details = _parse_details(example)
            self.assertEqual(details["vehicle_plate"], "ABC-123")
            self.assertEqual(details["validity_hours"], 48)
            draft = {**details, "stage": "confirm", "id": "draft"}
            result = localize(_prompt({"id": "demo"}, draft), lang)
            body = result["interactive"]["body"]["text"]
            self.assertNotIn("Confirm a visitor", body)
            for value in ("ABC-123", "1234", details["visitor_name"]):
                self.assertIn(value, body)
            with patch("app.services.gate_chat.issue_pass", return_value={
                "pass_code": "001247", "valid_until": "2026-12-18T09:00:00+00:00",
            }):
                issued = localize(_issue({}, draft), lang)
            self.assertIn("001247", issued["reply_text"])
            self.assertIn("02:00 PM PKT", issued["reply_text"])

    def test_preserve_dynamic_values(self):
        for lang in ("ur", "roman"):
            poll = choices("Walk-in", [("poll_vote:1", "Visitor pass")])
            menu = localize(poll, lang)["interactive"]
            self.assertEqual(menu["body"]["text"], "Walk-in")
            self.assertEqual(menu["action"]["buttons"][0]["reply"]["title"], "Visitor pass")
            msg = render("💰 *TOTAL AMOUNT DUE:* *Rs. 12,450*\n• *Reference ID:* `00123`", lang)
            self.assertIn("Rs. 12,450", msg)
            self.assertIn("00123", msg)
            self.assertNotIn("TOTAL AMOUNT", msg)

    def test_inbound_menu_and_signed_tap(self):
        import asyncio
        from unittest.mock import AsyncMock
        from app.api.v1.endpoints import whatsapp as wa
        store = {}
        redis = Mock()
        redis.get.side_effect = store.get
        redis.set.side_effect = store.__setitem__
        resident = {"id": "demo", "name": "Test", "phone_number": "+123456"}
        send = AsyncMock(return_value={"status": "success"})
        with (
            patch.object(wa.db_service, "get_resident_by_phone", return_value=resident),
            patch.object(wa.gemini_engine, "redis", redis),
            patch.object(wa.whatsapp_service, "send_interactive_message", send),
        ):
            asyncio.run(wa.process_inbound_message("first", "123456", "text", "اردو", None))
            menu = send.call_args.args[1]
            first = menu["action"]["sections"][0]["rows"][0]
            self.assertEqual(first["title"], "مہمان کا پاس")
            asyncio.run(wa.process_inbound_message("second", "123456", "interactive", first["id"], None))
            self.assertEqual(send.call_args.args[1]["action"]["buttons"][0]["reply"]["title"], "پاس بنائیں")
            asyncio.run(wa.process_inbound_message("third", "123456", "text", "Roman Urdu", None))
            self.assertEqual(send.call_args.args[1]["action"]["button"], "Sahulatein dekhein")
            asyncio.run(wa.process_inbound_message("fourth", "123456", "text", "English", None))
            self.assertEqual(send.call_args.args[1]["action"]["button"], "View services")

    def test_voice_preference_reaches_assistant(self):
        import asyncio
        from unittest.mock import AsyncMock
        from app.services import gemini

        engine = Mock()
        engine.redis = None
        engine._generate = AsyncMock(return_value={"spoken_language": "ur", "transcript": "پانی نہیں آ رہا"})
        engine.process_resident_message = AsyncMock(return_value={"reply_text": "OK"})
        with (
            patch.object(gemini, "USING_NEW_GENAI", True),
            patch.object(gemini.db_service, "upload_voice_note", return_value=None),
        ):
            for phone, preferred in (("+7201", "roman"), ("+7202", "ur")):
                if preferred == "ur":
                    _preference(None, phone, "Urdu", False)
                resident = {"phone_number": phone}
                asyncio.run(gemini.GeminiEngine.transcribe_and_process_audio(engine, resident, b"sample"))
                self.assertEqual(engine.process_resident_message.call_args.args[0]["_language"], preferred)

    def test_outbound_voucher_uses_saved_preference_and_preserves_account(self):
        import asyncio
        from app.services.resident_language import notification
        message = (
            "🧾 *MONTHLY MAINTENANCE VOUCHER*\n"
            "*TOTAL DUE:* *Rs. 14,500*\n*DUE DATE:* 2026-12-31\n\n"
            "*Society Bank Account:*\nAccount 001234\nVisitor pass\n\n"
            "_Please reply here with a photo/screenshot of your payment receipt once transferred._"
        )
        with patch("app.db.supabase._redis_client", Mock(get=Mock(return_value="ur"))):
            answer = asyncio.run(notification("12345", message))
        self.assertIn("ماہانہ", answer)
        self.assertIn("Account 001234\nVisitor pass", answer)
        self.assertIn("Rs. 14,500", answer)
        self.assertIn("2026-12-31", answer)
        self.assertNotIn("Please reply", answer)

    def test_text_and_voice_requests_open_the_signed_menu(self):
        import asyncio
        from unittest.mock import AsyncMock
        from app.api.v1.endpoints import whatsapp as wa
        from app.services import gemini
        resident = {"id": "demo", "society_id": "test", "name": "Test", "phone_number": "+88899"}
        send = AsyncMock(return_value={"status": "success"})
        with (
            patch.object(wa.db_service, "get_resident_by_phone", return_value=resident),
            patch.object(wa.db_service, "upload_voice_note", return_value=None),
            patch.object(wa.gemini_engine, "redis", None),
            patch.object(wa.gemini_engine, "client", Mock()),
            patch.object(gemini, "USING_NEW_GENAI", True),
            patch.object(wa.gemini_engine, "_generate", new_callable=AsyncMock) as ai,
            patch.object(wa.whatsapp_service, "download_media", AsyncMock(return_value=b"sample")),
            patch.object(wa.whatsapp_service, "send_interactive_message", send),
        ):
            for kind, message, label in [
                ("audio", "I need help", "Sahulatein dekhein"),
                ("text", "mujhy kaam hai", "Sahulatein dekhein"),
                ("audio", "مجھے کام ہے۔", "Sahulatein dekhein"),
                ("text", "مجھے کام ہے", "سہولتیں دیکھیں"),
                ("audio", "مجھے کام ہے۔", "سہولتیں دیکھیں"),
                ("audio", "I need help", "سہولتیں دیکھیں"),
                ("text", "I need help", "View services"),
            ]:
                send.reset_mock()
                ai.return_value = {"spoken_language": "ur", "transcript": message}
                audio = kind == "audio"
                asyncio.run(wa.process_inbound_message("msg", "88899", kind, "" if audio else message,
                                                       "sample" if audio else None))
                send.assert_awaited_once()
                menu = send.call_args.args[1]["action"]
                self.assertEqual(menu["button"], label)
                self.assertEqual(read_selection("demo", menu["sections"][0]["rows"][0]["id"]), ("gate_menu", []))
            self.assertEqual([c.args[0] for c in ai.await_args_list], ["audio"] * 4)

    def test_request_boundaries(self):
        from app.services.resident_routing import service_request
        for message in ("میرے پاس پانی نہیں ہے", "cancel gate pass", "gate pass for Ali 1234",
                        "gate pass not working", "گیٹ پر آگ لگی ہے", "vote 2", "pay my dues",
                        "مجھے کام ہے پانی نہیں آ رہا"):
            self.assertIsNone(service_request(message))
        for message, service in [
            ("میری شکایات", "complaints"), ("mera bill status", "dues"),
            ("ووٹنگ", "polls"), ("سہولت بک کرنی ہے", "amenities"), ("menu dikhao", "menu"),
            ("مجھے گیٹ پاس چاہیے", "gate"), ("Mjy gatepass bna do", "gate"),
            ("I need a visitor pass", "gate"), ("mujhe aik kaam hai", "menu"),
        ]:
            self.assertEqual(service_request(message), service)

    def test_spoken_language_is_independent_of_transcript(self):
        redis = Mock()
        store = {}
        redis.get.side_effect = store.get
        redis.set.side_effect = store.__setitem__
        self.assertEqual(_preference(redis, "75001", "I need help", True, "ur"), "roman")
        self.assertEqual(_preference(redis, "75001", "", False), "roman")
        self.assertEqual(_preference(redis, "75001", "اردو", False), "ur")
        self.assertEqual(_preference(redis, "75001", "I need a gate pass", True, "ur"), "ur")
        self.assertEqual(_preference(redis, "75001", "0042", True, "unknown"), "ur")
        self.assertEqual(_preference(redis, "75001", "I need help", True, "en"), "en")
