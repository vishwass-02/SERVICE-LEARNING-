import { useEffect } from "react";
import { SYNCED_EVENT } from "@/services/api";

export function useOnSynced(cb: () => void) {
  useEffect(() => {
    window.addEventListener(SYNCED_EVENT, cb);
    return () => window.removeEventListener(SYNCED_EVENT, cb);
  }, [cb]);
}
