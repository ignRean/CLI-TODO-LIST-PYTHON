// Web Push for PyTodo, using only WebCrypto:
// * message encryption: RFC 8291 with the "aes128gcm" content coding of RFC 8188 (one record)
// * the Authorization header: VAPID, RFC 8292 (an ES256 JWT signed with the server's key pair)
// No imports, so the Edge Function (Deno) and the tests (Node: node --test
// supabase/functions/pytodo-push/) load the same file. Keys are unpadded base64url strings:
// public keys are uncompressed P-256 points (65 bytes), private keys the 32-byte "d" value.

const subtle = globalThis.crypto.subtle;
const enc = new TextEncoder();

const RECORD_SIZE = 4096;
// One record holds the payload, a 0x02 delimiter and the 16-byte tag; with the 86-byte header
// the whole message stays within the 4096 bytes every push service has to accept.
export const MAX_PAYLOAD_BYTES = RECORD_SIZE - 86 - 1 - 16; // 3993

export function b64urlEncode(bytes) {
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function b64urlDecode(text) {
  const s = String(text).replace(/-/g, "+").replace(/_/g, "/").replace(/=+$/, "");
  const bin = atob(s + "===".slice((s.length + 3) % 4));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function concat(...parts) {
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

// A P-256 private key from its "d" value and its public point
function importPrivateKey(privateKey, publicKey, algorithm, usages) {
  const pub = b64urlDecode(publicKey);
  const jwk = {
    kty: "EC",
    crv: "P-256",
    d: b64urlEncode(b64urlDecode(privateKey)),
    x: b64urlEncode(pub.slice(1, 33)),
    y: b64urlEncode(pub.slice(33, 65)),
  };
  return subtle.importKey("jwk", jwk, { ...algorithm, namedCurve: "P-256" }, false, usages);
}

/** A new VAPID key pair for this server (scripts/generate_vapid_keys.mjs). */
export async function generateVapidKeys() {
  const pair = await subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  const jwk = await subtle.exportKey("jwk", pair.privateKey);
  const pub = new Uint8Array(await subtle.exportKey("raw", pair.publicKey));
  return { publicKey: b64urlEncode(pub), privateKey: jwk.d };
}

/** The Authorization header for one push service (its origin is the JWT audience). */
export async function vapidHeaders({ endpoint, publicKey, privateKey, subject, now }) {
  const iat = Math.floor(now ?? Date.now() / 1000);
  const header = b64urlEncode(enc.encode(JSON.stringify({ typ: "JWT", alg: "ES256" })));
  const claims = b64urlEncode(
    enc.encode(JSON.stringify({ aud: new URL(endpoint).origin, exp: iat + 12 * 3600, sub: subject })),
  );
  const key = await importPrivateKey(privateKey, publicKey, { name: "ECDSA" }, ["sign"]);
  // WebCrypto's ECDSA signature is r || s, which is the JWS format for ES256
  const sig = new Uint8Array(await subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, enc.encode(`${header}.${claims}`)));
  return { Authorization: `vapid t=${header}.${claims}.${b64urlEncode(sig)}, k=${publicKey}` };
}

/**
 * Encrypts a payload for one subscription (its p256dh key and auth secret).
 * salt and serverKeys are only passed by tests; normally both are new for every message.
 */
export async function encryptPayload({ p256dh, auth, payload, salt, serverKeys }) {
  const plaintext = typeof payload === "string" ? enc.encode(payload) : payload;
  if (plaintext.length > MAX_PAYLOAD_BYTES) {
    throw new Error(`push payload too large: ${plaintext.length} bytes (max ${MAX_PAYLOAD_BYTES})`);
  }
  const uaPublic = b64urlDecode(p256dh);
  const authSecret = b64urlDecode(auth);
  if (uaPublic.length !== 65 || uaPublic[0] !== 4) throw new Error("invalid p256dh key");
  if (authSecret.length !== 16) throw new Error("invalid auth secret");
  const msgSalt = salt ?? globalThis.crypto.getRandomValues(new Uint8Array(16));

  let serverPrivate;
  let serverPublic;
  if (serverKeys) {
    serverPublic = b64urlDecode(serverKeys.publicKey);
    serverPrivate = await importPrivateKey(serverKeys.privateKey, serverKeys.publicKey, { name: "ECDH" }, ["deriveBits"]);
  } else {
    const pair = await subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
    serverPrivate = pair.privateKey;
    serverPublic = new Uint8Array(await subtle.exportKey("raw", pair.publicKey));
  }

  const uaKey = await subtle.importKey("raw", uaPublic, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const ecdhSecret = new Uint8Array(await subtle.deriveBits({ name: "ECDH", public: uaKey }, serverPrivate, 256));
  const ikm = await hkdf(authSecret, ecdhSecret, concat(enc.encode("WebPush: info\0"), uaPublic, serverPublic), 32);
  const cek = await hkdf(msgSalt, ikm, enc.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(msgSalt, ikm, enc.encode("Content-Encoding: nonce\0"), 12);
  const aesKey = await subtle.importKey("raw", cek, "AES-GCM", false, ["encrypt"]);
  const ciphertext = new Uint8Array(
    await subtle.encrypt({ name: "AES-GCM", iv: nonce }, aesKey, concat(plaintext, new Uint8Array([2]))),
  );

  // Header: salt (16) | record size (uint32) | key id length (1) | key id = server public key (65)
  const header = new Uint8Array(21);
  header.set(msgSalt, 0);
  new DataView(header.buffer).setUint32(16, RECORD_SIZE);
  header[20] = serverPublic.length;
  return concat(header, serverPublic, ciphertext);
}

/**
 * Everything needed to POST one push message: { url, headers, body }.
 * @param {{endpoint: string, p256dh: string, auth: string}} sub
 * @param {string} payload  the JSON the service worker reads
 * @param {{ttl: number, urgency?: string, vapid: {publicKey: string, privateKey: string, subject: string}}} options
 */
export async function buildPushRequest(sub, payload, { ttl, urgency, vapid }) {
  const body = await encryptPayload({ p256dh: sub.p256dh, auth: sub.auth, payload });
  const { Authorization } = await vapidHeaders({
    endpoint: sub.endpoint,
    publicKey: vapid.publicKey,
    privateKey: vapid.privateKey,
    subject: vapid.subject,
  });
  const headers = {
    "Content-Encoding": "aes128gcm",
    "Content-Type": "application/octet-stream",
    TTL: String(Math.max(0, Math.floor(Number(ttl) || 0))),
    Authorization,
  };
  if (urgency) headers.Urgency = urgency;
  return { url: sub.endpoint, headers, body };
}
