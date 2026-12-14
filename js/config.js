// ============================================================================
// PyTodo web client: js/config.js
// Cloud (Supabase) client configuration.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 1. Cloud Client Configuration ---
const SUPABASE_URL = "https://hbmjlfdvrjmmqufbtieb.supabase.co";
const SUPABASE_ANON_KEY = "sb_publishable_hRyByLQBULkR7wBZ3i9pVA_i6420Yqs";
let supabaseClient = null;
try {
  if (window.supabase && typeof window.supabase.createClient === "function" && SUPABASE_URL && SUPABASE_ANON_KEY) {
    supabaseClient = window.supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
  }
} catch (e) {
  console.warn("[PyTodo] Supabase client initialization error:", e);
}
window.supabaseClient = supabaseClient;

// Push notifications (js/push.js): the public half of the key pair the pytodo-push Edge Function
// signs pushes with (scripts/generate_vapid_keys.mjs). Empty = push off, reminders only while open.
const PUSH_PUBLIC_KEY = "BPZIt2KNjxdVFcj7Ht_NtJhQzg0EbkK20wlPrBuyfjBiZq2bIYPkzWV7ZAm3kHB94MHWGVV8snp0jfSzBe9f83w";
