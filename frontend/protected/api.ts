import type { Reads, Identity, Credentials } from "./wire";

export class Problem extends Error {
  status: number;
  constructor(status: number) {
    super(
      (
        {
          401: "Session expired",
          403: "Access denied",
          404: "Unavailable or outside your access",
          408: "Request timed out",
          409: "Conflict. Refresh to continue",
          413: "Request too large",
          422: "Check the fields",
          0: "Connection unavailable",
        } as Record<number, string>
      )[status] ?? "Service unavailable"
    );
    this.status = status;
  }
}

type Options = {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  csrf?: string;
  query?: Record<string, string>;
  signal?: AbortSignal;
  binary?: boolean;
  attachment?: boolean;
};
export async function request<T>(
  path: string,
  options: Options = {}
): Promise<T> {
  if (!/^\/api\/[a-zA-Z0-9_./-]+$/.test(path) || path.includes(".."))
    throw new Problem(422);
  const { method = "GET", signal, query, body, csrf } = options;
  const headers = new Headers();
  if (method !== "GET") {
    if (!csrf && path !== "/api/login") throw new Problem(403);
    headers.set("X-CSRF-Token", path === "/api/login" ? "login" : csrf!);
  }
  const form = body instanceof FormData;
  if (body !== undefined && !form)
    headers.set("Content-Type", "application/json");
  try {
    const response = await fetch(
      path + (query ? "?" + new URLSearchParams(query) : ""),
      {
        method,
        headers,
        signal,
        credentials: "same-origin",
        redirect: "error",
        cache: "no-store",
        body: form ? body : JSON.stringify(body),
      }
    );
    if (!response.ok) throw new Problem(response.status);
    if (options.attachment) {
      if (response.status !== 200) throw new Problem(502);
      return response as T;
    }
    if (response.status === 204) return undefined as T;
    if (options.binary) return (await response.blob()) as T;
    if (!response.headers.get("content-type")?.includes("application/json"))
      throw new Problem(502);
    return await response.json();
  } catch (e) {
    if (
      signal?.aborted ||
      e instanceof Problem ||
      (e instanceof Error && e.name === "AbortError")
    )
      throw e;
    throw new Problem(e instanceof SyntaxError ? 502 : 0);
  }
}
export const login = (body: Credentials, signal: AbortSignal) =>
  request<Identity>("/api/login", { method: "POST", body, signal });
export const logout = (csrf: string, signal: AbortSignal) =>
  request<void>("/api/logout", { method: "POST", csrf, signal });
export function reader(signal: AbortSignal) {
  return <K extends keyof Reads>(
    template: K,
    params: Record<string, string> = {},
    query?: Record<string, string>
  ) =>
    request<Reads[K]>(
      template.replace(/\{(\w+)\}/g, (_, k) =>
        encodeURIComponent(params[k] ?? "")
      ),
      { signal, query }
    );
}

// One replaceable operation owns the whole visible workspace, including errors.
export class Gate {
  private controller?: AbortController;
  begin() {
    this.controller?.abort();
    this.controller = new AbortController();
    return this.controller.signal;
  }
  current(signal: AbortSignal) {
    return this.controller?.signal === signal && !signal.aborted;
  }
}

import type { Writes } from "./wire";
export function writer(signal: AbortSignal, csrf: string) {
  return <K extends keyof Writes>(
    operation: K,
    body: Writes[K][0],
    params: Record<string, string> = {}
  ) => {
    const [method, url] = operation.split(" ");
    const path = url.replace(/\{(\w+)\}/g, (_, k) =>
      encodeURIComponent(params[k] ?? "")
    );
    return request<Writes[K][1]>(path, {
      signal,
      csrf,
      method: method as Options["method"],
      body,
    });
  };
}
