# WhatsApp interactive services

The resident can ask WhatsApp for the service menu, report an issue, request a visitor pass, or ask to book a facility. Existing text and voice workflows remain available.

## Deployment

1. Apply migration `007_visitor_gate_access.sql` if it is still pending, then apply `008_whatsapp_amenity_reservations.sql`.
2. In the existing WhatsApp Business Account, create a Flow using [visitor_gate_pass.json](visitor_gate_pass.json), validate it in Meta's Flow Builder and publish it. Set its ID as `WHATSAPP_GATE_PASS_FLOW_ID` in the backend. The static Flow needs no separate data endpoint. While the ID is unset, the gate pass opens as a text prompt and still offers confirmation buttons once the details are captured.
3. Configure the existing Meta app secret for the signed webhook and confirm the backend's configured `WHATSAPP_GRAPH_VERSION` is supported by the Meta app.
4. Smoke-test with a verified resident in WhatsApp. Confirm receiving complaint selections, a completed gate form, and an amenity confirmation, using a society with bookable facilities and a technician directory.

## Operating rules

- Complaint availability choices describe when a resident can receive a visit. Technician names and shifts come from the directory. Staff still arrange the visit.
- Enable a facility for advance booking and enter daily 24-hour times such as `06:00 - 22:00 Daily` and a positive capacity. WhatsApp shows one-hour slots within the next seven calendar days in Pakistan time. Residents can reserve for one to eight people, up to the venue capacity. The database serializes capacity checks and blocks overlapping reservations for the same household.
- The service menu also supports viewing and cancelling upcoming amenity reservations, checking and resolving a complaint, voting on an open poll, and checking the latest voucher and receipt status.
- The webhook logs inbound-to-dispatch latency by message type. Compare text and interactive turns alongside existing Gemini timing and request counts. The backend resolves a tap without calling Gemini.
