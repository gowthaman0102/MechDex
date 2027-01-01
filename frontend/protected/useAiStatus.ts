import { useCallback, useEffect, useState } from "react";
import { request } from "./api";
import type { AIStatus } from "./wire";
import type { Controls } from "./workspace";

const CACHE_TTL_MS = 15_000;
let cachedKey = "";
let cachedValue: AIStatus | null = null;
let cachedAt = 0;
let inflightKey = "";
let inflightPromise: Promise<AIStatus> | null = null;
let inflightAbort: AbortController | null = null;
let cacheEpoch = 0;

export function clearAiStatusCache() {
  cacheEpoch += 1;
  cachedKey = "";
  cachedValue = null;
  cachedAt = 0;
  inflightAbort?.abort();
  inflightAbort = null;
  inflightKey = "";
  inflightPromise = null;
}

function fetchSharedAiStatus(key: string, force = false): Promise<AIStatus> {
  if (
    !force &&
    cachedKey === key &&
    cachedValue &&
    Date.now() - cachedAt < CACHE_TTL_MS
  ) {
    return Promise.resolve(cachedValue);
  }
  if (!force && inflightKey === key && inflightPromise) {
    return inflightPromise;
  }
  if (inflightKey !== key || force) {
    inflightAbort?.abort();
  }
  const epoch = cacheEpoch;
  const ctrl = new AbortController();
  inflightAbort = ctrl;
  inflightKey = key;
  const promise = request<AIStatus>("/api/ai/status", { signal: ctrl.signal })
    .then((res) => {
      if (cacheEpoch === epoch && inflightKey === key) {
        cachedKey = key;
        cachedValue = res;
        cachedAt = Date.now();
      }
      return res;
    })
    .finally(() => {
      if (inflightPromise === promise) {
        inflightPromise = null;
        inflightKey = "";
        inflightAbort = null;
      }
    });
  inflightPromise = promise;
  return promise;
}

export function useAiStatusControl(c: Controls): {
  status: AIStatus | null;
  recheck: () => void;
} {
  const key = `${c.identity.id}:${c.p?.role ?? ""}`;
  const [status, setStatus] = useState<AIStatus | null>(() =>
    cachedKey === key && cachedValue && Date.now() - cachedAt < CACHE_TTL_MS
      ? cachedValue
      : null
  );
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let alive = true;
    const force = tick > 0;
    fetchSharedAiStatus(key, force)
      .then((res) => {
        if (alive && c.active()) setStatus(res);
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
    };
  }, [key, tick]);

  const recheck = useCallback(() => {
    cachedKey = "";
    cachedValue = null;
    setStatus(null);
    setTick((n) => n + 1);
  }, []);

  return { status, recheck };
}

export function useAiStatus(c: Controls): AIStatus | null {
  return useAiStatusControl(c).status;
}
