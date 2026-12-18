from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from app.core.config import settings
from app.services.gemini import GeminiEngine


class GeminiRoutingTests(IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.object(settings, "GEMINI_API_KEY", ""):
            self.engine = GeminiEngine()
        self.generate = Mock()
        self.engine.client = SimpleNamespace(models=SimpleNamespace(generate_content=self.generate))

    def test_default_and_older_aliases_try_flash_lite_first(self):
        for name in ("gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.7-flash", "gemini-flash-latest", "gemini-3-flash-preview"):
            with self.subTest(name=name), patch.object(settings, "GEMINI_MODEL", name):
                self.assertEqual(
                    settings.gemini_model_candidates,
                    ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"],
                )

    def test_explicit_additional_model_is_a_fallback(self):
        with patch.object(settings, "GEMINI_MODEL", "models/gemini-custom"):
            self.assertEqual(
                settings.gemini_model_candidates,
                ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-custom"],
            )

    async def test_failed_model_is_skipped_on_the_next_request(self):
        missing = RuntimeError()
        missing.code = 404
        self.generate.side_effect = [missing, SimpleNamespace(text='{"action":"reply"}'), SimpleNamespace(text='{"spoken_language":"en","transcript":"hello"}')]
        diagnostics = {}
        with patch.object(settings, "GEMINI_MODEL", "gemini-3.6-flash"):
            self.assertEqual(await self.engine._generate("text", "Hello", diagnostics=diagnostics), {"action": "reply"})
            self.assertEqual(await self.engine._generate("audio", ["audio"]), {"spoken_language": "en", "transcript": "hello"})
        self.assertEqual(diagnostics["model"], "gemini-3.5-flash-lite")
        self.assertGreaterEqual(diagnostics["latency_ms"], 0)
        self.assertEqual(diagnostics["attempts"][0]["status"], 404)
        self.assertEqual([call.kwargs["model"] for call in self.generate.call_args_list],
                         ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"])

    async def test_flash_lite_outages_fall_back_to_flash(self):
        unavailable = RuntimeError()
        unavailable.code = 503
        self.generate.side_effect = [unavailable, unavailable, SimpleNamespace(text='{"action":"reply"}')]
        self.assertEqual(await self.engine._generate("text", "Hello"), {"action": "reply"})
        self.assertEqual([call.kwargs["model"] for call in self.generate.call_args_list],
                         ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash"])
        self.assertEqual(self.generate.call_args.kwargs["config"].thinking_config.thinking_level, "LOW")

    async def test_invalid_json_falls_back_without_disabling_the_model(self):
        self.generate.side_effect = [
            SimpleNamespace(text='["invalid shape"]'),
            SimpleNamespace(text='{"image_type":"irrelevant"}'),
            SimpleNamespace(text='{"action":"reply"}'),
        ]
        with patch.object(settings, "GEMINI_MODEL", "gemini-3.6-flash"):
            self.assertEqual(await self.engine._generate("image", ["image"]), {"image_type": "irrelevant"})
            self.assertEqual(await self.engine._generate("text", "Hello"), {"action": "reply"})
        self.assertEqual(self.generate.call_args.kwargs["model"], "gemini-3.1-flash-lite")

    async def test_audio_requires_spoken_language_and_nonempty_transcript(self):
        self.generate.side_effect = [
            SimpleNamespace(text='{"transcript":"I need help"}'),
            SimpleNamespace(text='{"spoken_language":"unknown","transcript":" "}'),
            SimpleNamespace(text='{"spoken_language":"ur","transcript":"مجھے کام ہے"}'),
        ]
        result = await self.engine._generate("audio", ["sample"])
        self.assertEqual(result["spoken_language"], "ur")
        self.assertEqual(self.generate.call_count, 3)
        self.assertIsNotNone(self.generate.call_args.kwargs["config"].response_schema)
