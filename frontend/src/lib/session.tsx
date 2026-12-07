import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { configureHttpApi } from "@/services/httpApi";
import { onTokenRefresh, signOutProvider } from "./auth";

/** Signed-in user. `token` is the API access token (absent in mock/demo mode and for guests). */
export interface User { name: string; phone: string; isGuest: boolean; token?: string }

const KEY = "ph.session";
const ONBOARD_KEY = "ph.onboarded";

function read<T>(key: string): T | null {
  try { const v = localStorage.getItem(key); return v ? (JSON.parse(v) as T) : null; } catch { return null; }
}
function write(key: string, v: unknown) {
  try { v === null ? localStorage.removeItem(key) : localStorage.setItem(key, JSON.stringify(v)); } catch { /* ignore */ }
}

// Module-level copy so the HTTP client has the token before any component effect runs.
// (React runs child effects before parent effects, so wiring this in a provider effect is too late
// for the first requests after a reload.)
let current: User | null = read<User>(KEY);
function persist(u: User | null) { current = u; write(KEY, u); }

configureHttpApi({
  token: () => current?.token ?? null,
  onUnauthorized: () => {
    persist(null);
    if (location.pathname !== "/login") location.assign("/login");
  },
});

interface SessionValue {
  user: User | null;
  onboarded: boolean;
  signIn: (u: User) => void;
  signOut: () => void;
  finishOnboarding: () => void;
}

const Ctx = createContext<SessionValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(current);
  const [onboarded, setOnboarded] = useState<boolean>(() => read<boolean>(ONBOARD_KEY) ?? false);
  const userRef = useRef(user);
  userRef.current = user;

  const signIn = useCallback((u: User) => { persist(u); setUser(u); }, []);
  const signOut = useCallback(() => { persist(null); setUser(null); void signOutProvider(); }, []);
  const finishOnboarding = useCallback(() => { setOnboarded(true); write(ONBOARD_KEY, true); }, []);

  useEffect(() => {
    let unsub = () => {};
    void onTokenRefresh((token) => {
      const u = userRef.current;
      if (u && token && token !== u.token) { const next = { ...u, token }; persist(next); setUser(next); }
    }).then((f) => { unsub = f; });
    return () => unsub();
  }, []);

  return <Ctx.Provider value={{ user, onboarded, signIn, signOut, finishOnboarding }}>{children}</Ctx.Provider>;
}

export function useSession() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}
