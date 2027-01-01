import { useEffect, useState } from "react";
import { request } from "./api";
import type { AIStatus } from "./wire";
import type { Controls } from "./workspace";

export function useAiStatus(c: Controls): AIStatus | null {
  const [status, setStatus] = useState<AIStatus | null>(null);

  useEffect(() => {
    let alive = true;
    const ctrl = new AbortController();
    request<AIStatus>("/api/ai/status", { signal: ctrl.signal })
      .then((res) => {
        if (alive) setStatus(res);
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (alive && c.active()) {
          setStatus({
            enabled: false,
            status: "unavailable",
            reason_code: "status_unavailable",
          });
        }
      });
    return () => {
      alive = false;
      ctrl.abort();
    };
  }, [c.identity.id, c.p?.role]);

  return status;
}
