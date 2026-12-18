# Resident WhatsApp languages

Send **Urdu**, **Roman Urdu**, or **English** as a standalone message to open the menu in that language. The assistant uses the script and wording of subsequent messages to follow language changes. Ambiguous messages can be misclassified. Tap a menu choice or send a number to keep the current language.

The webhook stores a language code in the existing Redis database under a hash of the normalized phone number. It uses a bounded process cache if Redis is unavailable. The cache is temporary and is not shared between workers. Urdu voice notes default to Roman Urdu unless Urdu script was selected. Gemini returns a spoken language tag and verbatim transcript in one call. The spoken language takes priority over transcript wording. Unclear speech uses the text detector and saved preference. Transcription still requires Gemini.

For new fixed replies, add the English source and both translations in `app/services/resident_copy.py`. Keep button IDs and business values unchanged. Unknown text falls back to its original wording. The translations apply to backend text and interactive messages. They do not replace Meta-approved outbound templates or translate custom poll content.

## Staging checks

1. Send “مجھے گیٹ پاس چاہیے”, tap the pass button and enter a test name, four example digits, “پیدل” and “۲ دن”. Verify that the confirmation stays in Urdu and cancel the draft.
2. Send “Roman Urdu”, choose dues, then ask “How much do I owe?” to switch back to English.
3. Use a test resident to check an Urdu voice note, complaint booking, poll and maintenance voucher. Compare account information, dates, amounts and reference numbers to the originals.

Run `python -m pytest tests -q` from the backend directory.
