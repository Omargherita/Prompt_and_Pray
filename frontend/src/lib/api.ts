export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(path, {
    ...options,
    headers,
    credentials: "include",
  });

  if (!res.ok) {
    let detail: unknown = null;
    let message = `Request failed (${res.status})`;
    try {
      const json = await res.json();
      detail = json.detail;
      if (typeof json.detail === "string") {
        message = json.detail;
      } else if (json.detail && typeof json.detail === "object" && "error" in json.detail) {
        message = String((json.detail as { error: unknown }).error);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, message, detail);
  }
  return res.json() as Promise<T>;
}

export function getWsUrl(sessionId: number): string {
  if (typeof window === "undefined") return "";
  const localHosts = ["localhost", "127.0.0.1", "[::1]"];
  if (process.env.NEXT_PUBLIC_API_URL && localHosts.includes(window.location.hostname)) {
    const api = new URL(process.env.NEXT_PUBLIC_API_URL);
    // The session cookie belongs to the browser host, even if the proxy uses a loopback alias.
    if (localHosts.includes(api.hostname)) api.hostname = window.location.hostname;
    api.protocol = api.protocol === "https:" ? "wss:" : "ws:";
    return new URL(`/ws/chat/${sessionId}`, api).href;
  }
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.hostname}:8000/ws/chat/${sessionId}`;
}
