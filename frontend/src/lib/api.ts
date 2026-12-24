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
  options: RequestInit = {},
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
      detail = json.detail ?? json;
      if (typeof json.detail === "string") {
        message = json.detail;
      } else if (
        json.detail &&
        typeof json.detail === "object" &&
        "error" in json.detail
      ) {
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
  if (
    process.env.NEXT_PUBLIC_API_URL &&
    localHosts.includes(window.location.hostname)
  ) {
    const api = new URL(process.env.NEXT_PUBLIC_API_URL);
    // The session cookie belongs to the browser host, even if the proxy uses a loopback alias.
    if (localHosts.includes(api.hostname))
      api.hostname = window.location.hostname;
    api.protocol = api.protocol === "https:" ? "wss:" : "ws:";
    return new URL(`/ws/chat/${sessionId}`, api).href;
  }
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.hostname}:8000/ws/chat/${sessionId}`;
}

export function errorText(error: unknown, lang: "ar" | "en") {
  const ar = lang === "ar";
  if (!(error instanceof ApiError))
    return ar
      ? "تعذر الاتصال بالخادم. تحقق من اتصالك وحاول مجددًا."
      : "Could not reach the server. Check your connection and retry.";
  const detail = error.detail as Record<string, unknown> | null;
  const localized =
    detail?.[lang] ?? detail?.["message_" + lang] ?? detail?.["error_" + lang];
  if (typeof localized === "string") return localized;
  const messages: Record<number, [string, string]> = {
    400: [
      "تعذر تنفيذ الطلب. راجع البيانات المدخلة وحاول مجددًا.",
      "Check your entries and try again.",
    ],
    401: [
      "تحقق من البريد وكلمة المرور وسجّل الدخول مجددًا.",
      "Check your email and password and sign in again.",
    ],
    403: [
      "ليس لديك إذن بهذا الإجراء. تحقق من الحساب والشبكة.",
      "Access denied. Check your account and network.",
    ],
    404: [
      "لم يعد السجل متاحًا. حدّث الصفحة.",
      "This record is unavailable. Refresh the page.",
    ],
    409: [
      "هذه البيانات مسجلة مسبقًا. راجعها قبل المحاولة مجددًا.",
      "This entry already exists. Review it before trying again.",
    ],
    413: ["الملف كبير جدًا. اختر ملفًا أصغر.", "Choose a smaller file."],
    415: [
      "نوع الملف غير مدعوم. تحقق من الصيغة المطلوبة.",
      "Check the required file format and choose a supported file.",
    ],
    422: [
      "راجع الحقول المطلوبة وصيغة البيانات.",
      "Check required fields and data formats.",
    ],
    429: [
      "محاولات كثيرة. انتظر دقيقة ثم حاول مجددًا.",
      "Too many attempts. Wait a minute and retry.",
    ],
  };
  return (
    messages[error.status]?.[ar ? 0 : 1] ??
    (ar
      ? "تعذر إكمال الطلب. حاول مجددًا لاحقًا."
      : "Could not complete this request. Try again later.")
  );
}
