// Tests for scripts/generate_vapid_keys.mjs (run as a real process).
// Run: node --test supabase/functions/pytodo-push/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT = fileURLToPath(new URL("../../../scripts/generate_vapid_keys.mjs", import.meta.url));

test("key script writes the three secrets once and prints only the public key", () => {
  const dir = mkdtempSync(join(tmpdir(), "pytodo-keys-"));
  try {
    const file = join(dir, "pytodo-push.env");
    const first = spawnSync(process.execPath, [SCRIPT, file], { encoding: "utf8" });
    assert.equal(first.status, 0, first.stderr);
    const text = readFileSync(file, "utf8");
    const env = Object.fromEntries(text.trim().split("\n").map((line) => line.split(/=(.*)/s).slice(0, 2)));
    assert.deepEqual(Object.keys(env), ["PYTODO_VAPID_PUBLIC_KEY", "PYTODO_VAPID_PRIVATE_KEY", "PYTODO_VAPID_SUBJECT"]);
    assert.match(env.PYTODO_VAPID_PUBLIC_KEY, /^B[\w-]{86}$/);
    assert.match(env.PYTODO_VAPID_PRIVATE_KEY, /^[\w-]{43}$/);
    assert.equal(env.PYTODO_VAPID_SUBJECT, "https://pytodo.netlify.app");
    assert.ok(first.stdout.includes(env.PYTODO_VAPID_PUBLIC_KEY), "prints the public key for js/config.js");
    assert.ok(!first.stdout.includes(env.PYTODO_VAPID_PRIVATE_KEY), "never prints the private key");

    const second = spawnSync(process.execPath, [SCRIPT, file], { encoding: "utf8" });
    assert.notEqual(second.status, 0, "refuses to overwrite existing keys");
    assert.equal(readFileSync(file, "utf8"), text);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("key script needs a file name", () => {
  const r = spawnSync(process.execPath, [SCRIPT], { encoding: "utf8" });
  assert.equal(r.status, 2);
  assert.match(r.stderr, /Usage/);
});
