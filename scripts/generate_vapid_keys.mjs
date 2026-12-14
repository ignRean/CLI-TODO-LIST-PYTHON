// Makes the key pair the pytodo-push Edge Function signs push messages with (VAPID).
//
// Usage: node scripts/generate_vapid_keys.mjs <file.env>
//
// Writes PYTODO_VAPID_PUBLIC_KEY, PYTODO_VAPID_PRIVATE_KEY and PYTODO_VAPID_SUBJECT to the file
// and prints only the public key, which goes into js/config.js (PUSH_PUBLIC_KEY). Keep the file
// outside the repo: the private key belongs only in the Supabase secrets
// (npx supabase secrets set --env-file <file.env>). Delete the file afterwards.
// New keys mean every device signs up again the next time PyTodo starts.
import { writeFileSync } from "node:fs";
import { generateVapidKeys } from "../supabase/functions/pytodo-push/webpush.mjs";

const out = process.argv[2];
if (!out) {
  console.error("Usage: node scripts/generate_vapid_keys.mjs <file.env>");
  process.exit(2);
}

const { publicKey, privateKey } = await generateVapidKeys();
try {
  writeFileSync(
    out,
    `PYTODO_VAPID_PUBLIC_KEY=${publicKey}\nPYTODO_VAPID_PRIVATE_KEY=${privateKey}\nPYTODO_VAPID_SUBJECT=https://pytodo.netlify.app\n`,
    { flag: "wx", mode: 0o600 }, // never overwrite existing keys
  );
} catch (err) {
  console.error(err && err.code === "EEXIST" ? `${out} already exists; not overwriting it.` : String(err));
  process.exit(1);
}

console.log(`Wrote ${out}. Next:`);
console.log(`  1. In js/config.js: const PUSH_PUBLIC_KEY = "${publicKey}";`);
console.log(`  2. npx supabase secrets set --env-file "${out}" --remote=<project-ref>`);
console.log("  3. Delete the file once the secrets are set.");
