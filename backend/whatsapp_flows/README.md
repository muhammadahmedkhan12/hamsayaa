# WhatsApp interactive services

The resident can ask WhatsApp for the service menu, report an issue, request a visitor pass, or ask to book a facility. Existing text and voice workflows remain available.

## Deployment

1. Apply migrations `007_visitor_gate_access.sql` and `008_whatsapp_amenity_reservations.sql` if pending.
2. Configure the Meta app secret for the signed webhook and confirm the configured `WHATSAPP_GRAPH_VERSION` is supported by the Meta app. Gate pass drafts use Upstash Redis.
3. Smoke-test by asking for a gate pass from a verified resident. Tap **Request a pass**, send the visitor name, last four CNIC digits, walk-in or vehicle registration, and validity in one message or across multiple replies. Try an unformatted reply and the walk-in, validity, and edit controls before tapping **Confirm pass**. Verify and record admission in the gate dashboard. Also test complaint selections and an amenity confirmation with a configured facility.
4. The resident pilot uses standard WhatsApp buttons and lists. The Flow JSON is retained as an inactive prototype and has no production configuration.

## Operating rules

- Complaint availability choices describe when a resident can receive a visit. Technician names and shifts come from the directory. Staff still arrange the visit.
- Enable a facility for advance booking and enter daily 24-hour times such as `06:00 - 22:00 Daily` and a positive capacity. WhatsApp shows one-hour slots within the next seven calendar days in Pakistan time. Residents can reserve for one to eight people, up to the venue capacity. The database serializes capacity checks and blocks overlapping reservations for the same household.
- The service menu also supports viewing and cancelling upcoming amenity reservations, checking and resolving a complaint, voting on an open poll, and checking the latest voucher and receipt status.
- The webhook logs inbound-to-dispatch latency by message type. Compare text and interactive turns alongside existing Gemini timing and request counts. The backend resolves a tap without calling Gemini.
