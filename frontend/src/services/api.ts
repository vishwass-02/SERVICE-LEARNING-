import type { Api } from "./types";
import { mockApi } from "./mockApi";
import { httpApi } from "./httpApi";

/**
 * VITE_API_URL set   → real FastAPI backend (Phase 3+).
 * VITE_API_URL unset → on-device mock; every result is labelled DEMO.
 */
export const IS_REMOTE = !!import.meta.env.VITE_API_URL;
export const IS_DEMO = !IS_REMOTE;
const impl: Api = IS_REMOTE ? httpApi : mockApi;

/** Fired on window after queued offline scans were uploaded, so open screens can refresh. */
export const SYNCED_EVENT = "ph:synced";
let inFlight: Promise<number> | null = null;

export const api: Api = {
  ...impl,
  // Single-flight: the shell and a page may both trigger a sync when the network returns.
  syncPending() {
    inFlight ??= impl.syncPending()
      .then((n) => { if (n > 0) window.dispatchEvent(new CustomEvent(SYNCED_EVENT, { detail: n })); return n; })
      .finally(() => { inFlight = null; });
    return inFlight;
  },
};
export * from "./types";
