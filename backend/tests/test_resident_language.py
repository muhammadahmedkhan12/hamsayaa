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
