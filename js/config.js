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
