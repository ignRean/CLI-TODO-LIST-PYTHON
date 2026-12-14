// Test helpers for the pytodo-push tests (never imported by index.ts, so never deployed).
// decryptPush() is what a browser does with a push message (RFC 8291), written independently
// of webpush.mjs so the tests don't check the module against itself.
import assert from "node:assert/strict";

const subtle = globalThis.crypto.subtle;
const enc = new TextEncoder();

export const bytes = (b64url) => new Uint8Array(Buffer.from(b64url, "base64url"));
export const b64 = (u8) => Buffer.from(u8).toString("base64url");

// The subscriber (browser) keys from RFC 8291 Appendix A
export const SUBSCRIBER = {
  p256dh: "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
  privateKey: "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
  auth: "BTBZMqHH6r4Tts7J_aSIgg",
};

export function concat(...parts) {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let offset = 0;
  for (const p of parts) {
    out.set(p, offset);
    offset += p.length;
  }
  return out;
}

async function hkdf(salt, ikm, info, length) {
  const key = await subtle.importKey("raw", ikm, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt, info }, key, length * 8));
}

/** -> { plaintext, rs, idlen } for a message encrypted to `subscriber`. */
export async function decryptPush(body, subscriber = SUBSCRIBER) {
  const salt = body.slice(0, 16);
  const rs = new DataView(body.buffer, body.byteOffset).getUint32(16);
  const idlen = body[20];
  const asPublic = body.slice(21, 21 + idlen);
  const ua = bytes(subscriber.p256dh);
  const uaKey = await subtle.importKey(
    "jwk",
    { kty: "EC", crv: "P-256", d: subscriber.privateKey, x: b64(ua.slice(1, 33)), y: b64(ua.slice(33, 65)) },
    { name: "ECDH", namedCurve: "P-256" },
    false,
    ["deriveBits"],
  );
  const asKey = await subtle.importKey("raw", asPublic, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const secret = new Uint8Array(await subtle.deriveBits({ name: "ECDH", public: asKey }, uaKey, 256));
  const ikm = await hkdf(bytes(subscriber.auth), secret, concat(enc.encode("WebPush: info\0"), ua, asPublic), 32);
  const cek = await hkdf(salt, ikm, enc.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(salt, ikm, enc.encode("Content-Encoding: nonce\0"), 12);
  const key = await subtle.importKey("raw", cek, "AES-GCM", false, ["decrypt"]);
  const padded = new Uint8Array(await subtle.decrypt({ name: "AES-GCM", iv: nonce }, key, body.slice(21 + idlen)));
  let end = padded.length - 1;
  while (end >= 0 && padded[end] === 0) end--;
  assert.equal(padded[end], 2, "the last record ends with the 0x02 delimiter");
  return { plaintext: new TextDecoder().decode(padded.slice(0, end)), rs, idlen };
}
