/**
 * Sign-in providers.
 *  - Supabase phone OTP: when VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY are set (production).
 *  - Dev login: POST /api/dev/login on the backend (APP_ENV=dev only). No SMS, for local testing.
 * supabase-js is loaded only when needed, so it never weighs down the dev/mock builds.
 */
import { ApiError } from "@/services/types";

const API = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const SB_URL = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const SB_KEY = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined;

export type AuthMode = "supabase" | "dev" | "none";
export const AUTH_MODE: AuthMode = SB_URL && SB_KEY ? "supabase" : API ? "dev" : "none";

export interface Session { token: string; refreshToken?: string; expiresAt?: number }

async function supabase() {
  const { createClient } = await import("@supabase/supabase-js");
  return createClient(SB_URL!, SB_KEY!, { auth: { persistSession: true, autoRefreshToken: true } });
}

/** Step 1 (OTP only): send the SMS code. */
export async function sendOtp(phone10: string): Promise<void> {
  const sb = await supabase();
  const { error } = await sb.auth.signInWithOtp({ phone: "+91" + phone10 });
  if (error) throw new ApiError(400, "OTP_SEND_FAILED", error.message);
}

/** Step 2 (OTP) or the only step (dev): returns an access token for the API. */
export async function verify(phone10: string, code: string | null, name: string): Promise<Session> {
  if (AUTH_MODE === "supabase") {
    const sb = await supabase();
    const { data, error } = await sb.auth.verifyOtp({ phone: "+91" + phone10, token: code ?? "", type: "sms" });
    if (error || !data.session) throw new ApiError(400, "OTP_INVALID", error?.message ?? "Invalid code");
    return { token: data.session.access_token, refreshToken: data.session.refresh_token, expiresAt: data.session.expires_at };
  }
  const res = await fetch(`${API}/api/dev/login`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phone: phone10, name }),
  }).catch(() => { throw new ApiError(0, "NETWORK", "No connection"); });
  const body = await res.json();
  if (!res.ok) throw new ApiError(res.status, body?.error?.code ?? "LOGIN_FAILED", body?.error?.message ?? "Login failed");
  return { token: body.access_token };
}

/** Supabase access tokens expire hourly; refresh before calling the API. */
export async function currentSupabaseToken(): Promise<string | null> {
  if (AUTH_MODE !== "supabase") return null;
  const sb = await supabase();
  const { data } = await sb.auth.getSession();
  return data.session?.access_token ?? null;
}

export async function signOutProvider(): Promise<void> {
  if (AUTH_MODE === "supabase") await (await supabase()).auth.signOut();
}

/** Keep the stored access token fresh (Supabase rotates it about hourly). Returns an unsubscribe function. */
export async function onTokenRefresh(cb: (token: string | null) => void): Promise<() => void> {
  if (AUTH_MODE !== "supabase") return () => {};
  const sb = await supabase();
  const { data } = sb.auth.onAuthStateChange((_event, session) => cb(session?.access_token ?? null));
  return () => data.subscription.unsubscribe();
}
