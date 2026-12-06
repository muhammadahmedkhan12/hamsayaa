const { isIP } = require('node:net');

const MAX_BODY = 8192;
const fields = new Set(['name','email','phone','society','location','role','unit_count','requirements','turnstile_token']);
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function config() {
  const { BOOKING_WEBSITE_ORIGIN: origin, PORTAL_BOOKING_URL: portal,
    BOOKING_INTAKE_SECRET: secret, BOOKING_TURNSTILE_SITE_KEY: siteKey } = process.env;
  try {
    const address = new URL(portal);
    if (new URL(origin).origin !== origin || !origin.startsWith('https://') ||
        address.protocol !== 'https:' || address.pathname !== '/api/public/bookings' ||
        address.search || address.hash || address.username || address.password || !siteKey || !secret || secret.length < 32) return null;
    return { origin, portal, secret, siteKey };
  } catch { return null; }
}

module.exports = async function booking(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  const reject = (status, message) => res.status(status).json({ message });
  const settings = config();
  if (!settings) return reject(503, 'Online booking is unavailable right now.');
  if (req.method === 'GET') return res.status(200).json({ site_key: settings.siteKey });
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'GET, POST');
    return reject(405, 'Use the booking form to submit your request.');
  }
  if (req.headers.origin !== settings.origin) return reject(403, 'Open the booking form on the HamSayaa website.');
  if (String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase() !== 'application/json') {
    return reject(415, 'Use the booking form to submit your request.');
  }
  const key = req.headers['idempotency-key'];
  if (typeof key !== 'string' || !UUID4.test(key)) return reject(400, 'Reload the page before submitting.');
  // Vercel sets this header. Never accept an IP supplied in the browser payload.
  const ip = req.headers['x-vercel-forwarded-for'];
  if (typeof ip !== 'string' || !isIP(ip)) return reject(503, 'Online booking is unavailable right now.');
  let body;
  try {
    if (Number(req.headers['content-length']) > MAX_BODY) return reject(413, 'The request is too long.');
    body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
    if (!body || typeof body !== 'object' || Array.isArray(body) || Object.keys(body).some(name => !fields.has(name))) {
      return reject(422, 'Check the booking form and submit again.');
    }
    body = JSON.stringify(body);
    if (Buffer.byteLength(body) > MAX_BODY) return reject(413, 'The request is too long.');
  } catch { return reject(422, 'Check the booking form and submit again.'); }
  try {
    const reply = await fetch(settings.portal, {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(11000),
      headers: { 'Content-Type': 'application/json', Origin: settings.origin,
        Authorization: 'Bearer ' + settings.secret, 'Idempotency-Key': key, 'X-Booking-Client-IP': ip },
      body,
    });
    const result = await reply.json();
    if ((reply.status === 200 || reply.status === 201) && result.accepted === true && /^HS-[A-F0-9]{32}$/.test(result.reference)) {
      return res.status(reply.status).json({ accepted: true, reference: result.reference });
    }
    if (reply.status === 429) {
      res.setHeader('Retry-After', '600');
      return reject(429, 'Too many requests. Please try again in a few minutes.');
    }
    if (reply.status === 422) {
      const detail = typeof result.detail === 'string' ? result.detail : '';
      if (detail.startsWith('Complete ') || detail.startsWith('turnstile_token:')) {
        return reject(422, 'Complete the spam check again before submitting.');
      }
      if (detail.startsWith('email:')) return reject(422, 'Enter a valid email address.');
      if (detail.startsWith('phone:')) return reject(422, 'Enter a valid phone number.');
      return reject(422, 'Review the form fields and try again.');
    }
    if (reply.status === 409) return reject(409, 'This attempt conflicts with an earlier request. Contact HamSayaa if you already submitted it.');
    if (reply.status === 503 && result.detail === 'Spam verification is temporarily unavailable. Please retry.') {
      return reject(503, 'The spam check is temporarily unavailable. Please try again.');
    }
    if (reply.status === 503 && result.detail === 'Portal data is temporarily unavailable.') {
      return reject(503, 'Booking storage is temporarily unavailable. Please try again with the same details.');
    }
    if (reply.status === 503 && result.detail === 'Portal configuration is incomplete.') {
      return reject(503, 'The booking service setup is incomplete. Please use the contact email on this page.');
    }
    return reject(503, 'We could not confirm your request. Try again with the same details.');
  } catch { return reject(503, 'We could not confirm your request. Try again with the same details.'); }
};
