// Tests for webpush.mjs: Web Push encryption (RFC 8291) and VAPID signing (RFC 8292).
// Run: node --test supabase/functions/pytodo-push/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MAX_PAYLOAD_BYTES,
  b64urlEncode,
  b64urlDecode,
  buildPushRequest,
  encryptPayload,
  generateVapidKeys,
  vapidHeaders,
} from "./webpush.mjs";

import { b64, bytes, concat, decryptPush } from "./testing.mjs";

const subtle = globalThis.crypto.subtle;
const enc = new TextEncoder();

// RFC 8291 Appendix A
const RFC = {
  plaintext: "When I grow up, I want to be a watermelon",
  asPublic: "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
  asPrivate: "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
  uaPublic: "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
  uaPrivate: "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
  salt: "DGv6ra1nlYgDCS1FRnbzlw",
  auth: "BTBZMqHH6r4Tts7J_aSIgg",
  header:
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
  ciphertext: "8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ",
};

test("matches the RFC 8291 example byte for byte", async () => {
  const body = await encryptPayload({
    p256dh: RFC.uaPublic,
    auth: RFC.auth,
    payload: RFC.plaintext,
    salt: bytes(RFC.salt),
    serverKeys: { publicKey: RFC.asPublic, privateKey: RFC.asPrivate },
  });
  const expected = concat(bytes(RFC.header), bytes(RFC.ciphertext));
  assert.equal(expected.length, 86 + 58);
  assert.deepEqual(new Uint8Array(body), expected);
});

test("a fresh message decrypts with the subscriber's private key", async () => {
  const body = await encryptPayload({ p256dh: RFC.uaPublic, auth: RFC.auth, payload: '{"title":"Due in 15 min"}' });
  const out = await decryptPush(body, { p256dh: RFC.uaPublic, privateKey: RFC.uaPrivate, auth: RFC.auth });
  assert.equal(out.plaintext, '{"title":"Due in 15 min"}');
  assert.equal(out.rs, 4096);
  assert.equal(out.idlen, 65);
  const again = await encryptPayload({ p256dh: RFC.uaPublic, auth: RFC.auth, payload: '{"title":"Due in 15 min"}' });
  assert.notDeepEqual(again.slice(0, 16), body.slice(0, 16), "a new random salt every time");
});

test("refuses payloads over the limit", async () => {
  assert.equal(MAX_PAYLOAD_BYTES, 3993);
  const full = await encryptPayload({ p256dh: RFC.uaPublic, auth: RFC.auth, payload: "x".repeat(3993) });
  assert.equal(full.length, 4096, "the largest payload fills one 4096-byte message");
  await assert.rejects(
    encryptPayload({ p256dh: RFC.uaPublic, auth: RFC.auth, payload: "x".repeat(3994) }),
    /too large/,
  );
});

test("VAPID: ES256 JWT for the endpoint's origin, under 24h, verifiable with k", async () => {
  const keys = await generateVapidKeys();
  const now = 1800000000;
  const { Authorization } = await vapidHeaders({
    endpoint: "https://fcm.googleapis.com/fcm/send/abc:def",
    publicKey: keys.publicKey,
    privateKey: keys.privateKey,
    subject: "https://pytodo.netlify.app",
    now,
  });
  const m = /^vapid t=([\w-]+)\.([\w-]+)\.([\w-]+), k=([\w-]+)$/.exec(Authorization);
  assert.ok(m, `unexpected header: ${Authorization}`);
  const [, h, p, s, k] = m;
  assert.equal(k, keys.publicKey);
  assert.deepEqual(JSON.parse(Buffer.from(h, "base64url").toString()), { typ: "JWT", alg: "ES256" });
  const claims = JSON.parse(Buffer.from(p, "base64url").toString());
  assert.equal(claims.aud, "https://fcm.googleapis.com");
  assert.equal(claims.sub, "https://pytodo.netlify.app");
  assert.ok(claims.exp - now >= 3600 && claims.exp - now <= 86400, `exp is ${claims.exp - now}s ahead`);
  const verifyKey = await subtle.importKey("raw", bytes(k), { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
  const ok = await subtle.verify({ name: "ECDSA", hash: "SHA-256" }, verifyKey, bytes(s), enc.encode(`${h}.${p}`));
  assert.ok(ok, "the signature verifies with the public key in k");
});

test("generated keys: 65-byte point starting 0x04, 32-byte private key", async () => {
  const a = await generateVapidKeys();
  const b = await generateVapidKeys();
  const pub = bytes(a.publicKey);
  assert.equal(pub.length, 65);
  assert.equal(pub[0], 4);
  assert.equal(bytes(a.privateKey).length, 32);
  assert.notEqual(a.privateKey, b.privateKey);
  assert.doesNotMatch(a.publicKey + a.privateKey, /[=+/]/, "unpadded base64url");
});

test("buildPushRequest sets the Web Push headers", async () => {
  const vapid = { ...(await generateVapidKeys()), subject: "https://pytodo.netlify.app" };
  const sub = { endpoint: "https://web.push.apple.com/QGuQyavXutnMH", p256dh: RFC.uaPublic, auth: RFC.auth };
  const payload = '{"title":"PyTodo","body":"Push works"}';
  const req = await buildPushRequest(sub, payload, { ttl: 600, urgency: "high", vapid });
  assert.equal(req.url, sub.endpoint);
  assert.equal(req.headers["Content-Encoding"], "aes128gcm");
  assert.equal(req.headers["Content-Type"], "application/octet-stream");
  assert.equal(req.headers.TTL, "600");
  assert.equal(req.headers.Urgency, "high");
  assert.match(req.headers.Authorization, /^vapid t=[\w-]+\.[\w-]+\.[\w-]+, k=/);
  assert.equal(req.body.length, 86 + enc.encode(payload).length + 1 + 16);
  const out = await decryptPush(req.body, { p256dh: RFC.uaPublic, privateKey: RFC.uaPrivate, auth: RFC.auth });
  assert.equal(out.plaintext, payload);
});

test("base64url round trip, no padding", () => {
  const sample = new Uint8Array([0, 1, 62, 63, 250, 251, 252, 253, 254, 255]);
  const text = b64urlEncode(sample);
  assert.equal(text, b64(sample));
  assert.deepEqual(b64urlDecode(text), sample);
  assert.deepEqual(b64urlDecode(Buffer.from(sample).toString("base64")), sample, "accepts padding and +/");
});
