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

function asStringList(value: unknown): string[] {
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed ? [trimmed] : [];
  }
  if (Array.isArray(value)) {
    return value
      .map((item) =>
        typeof item === "string" ? item.trim() : String(item ?? "").trim(),
      )
      .filter(Boolean);
  }
  return [];
}

function stageLabel(stage: unknown, ar: boolean): string {
  if (stage === 1 || stage === "1") {
    return ar
      ? "المرحلة: فحص نوع وصلاحية الملف"
      : "Stage: File type & safety check";
  }
  if (stage === 2 || stage === "2") {
    return ar
      ? "المرحلة: قراءة المحتوى والتحقق منه"
      : "Stage: Content parsing & validation";
  }
  if (typeof stage === "string" && stage.trim()) {
    return ar ? `المرحلة: ${stage.trim()}` : `Stage: ${stage.trim()}`;
  }
  return "";
}

function slotLabel(slot: unknown, ar: boolean): string {
  const map: Record<string, [string, string]> = {
    catalog: ["دليل المواد (catalog.csv)", "Course catalog (catalog.csv)"],
    timetable: ["جدول الشعب (timetable.csv)", "Timetable (timetable.csv)"],
    guide: ["دليل التسجيل", "Registration guide"],
    study_plan: ["خطة دراسية", "Study plan"],
    study_plan_csv: ["ملف خطة/كشف علامات CSV", "Transcript/plan CSV"],
    non_hu_university: [
      "خطة من جامعة أخرى غير الجامعة الهاشمية",
      "Non-Hashemite University plan",
    ],
    unknown: ["نوع ملف غير معروف", "Unrecognized file type"],
  };
  if (typeof slot === "string" && slot in map) {
    return (ar ? "المحتوى المكتشف: " : "Detected content: ") + map[slot][ar ? 0 : 1];
  }
  return "";
}

export function errorText(error: unknown, lang: "ar" | "en") {
  const ar = lang === "ar";
  if (!(error instanceof ApiError)) {
    return ar
      ? "تعذر الاتصال بالخادم. تحقق من اتصالك وحاول مجددًا."
      : "Could not reach the server. Check your connection and retry.";
  }

  const messages: Record<number, [string, string]> = {
    400: [
      "تعذر تنفيذ الطلب. راجع البيانات المدخلة وحاول مجددًا.",
      "Check your entries and try again.",
    ],
    401: [
      "تحقق من بيانات الدخول وسجّل الدخول مجددًا.",
      "Check your credentials and sign in again.",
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

  const fallback =
    messages[error.status]?.[ar ? 0 : 1] ??
    (error.status >= 500
      ? ar
        ? `حدث خطأ داخلي في الخادم (${error.status}). حاول مجددًا بعد لحظة.`
        : `Internal server error (${error.status}). Please try again shortly.`
      : ar
        ? "تعذر إكمال الطلب. حاول مجددًا لاحقًا."
        : "Could not complete this request. Try again later.");

  if (typeof error.detail === "string" && error.detail.trim()) {
    return error.detail.trim();
  }

  if (Array.isArray(error.detail)) {
    const items = error.detail
      .slice(0, 5)
      .map((entry) => {
        if (!entry || typeof entry !== "object") return String(entry ?? "").trim();
        const rec = entry as { loc?: unknown; msg?: unknown };
        const locParts = Array.isArray(rec.loc)
          ? rec.loc
              .map(String)
              .filter((p) => p !== "body" && p !== "query" && p !== "path")
          : [];
        const field = locParts.join(".");
        const msg = typeof rec.msg === "string" ? rec.msg.trim() : "";
        if (field && msg) return `• ${field}: ${msg}`;
        return msg ? `• ${msg}` : "";
      })
      .filter(Boolean);
    if (items.length) {
      return [
        ar ? "بعض الحقول غير صالحة:" : "Some fields are invalid:",
        ...items,
      ].join("\n");
    }
    return fallback;
  }

  const detail =
    error.detail && typeof error.detail === "object"
      ? (error.detail as Record<string, unknown>)
      : null;

  if (!detail) return fallback;

  const localized =
    detail[lang] ??
    detail["message_" + lang] ??
    detail["error_" + lang] ??
    (typeof detail.message === "string" ? detail.message : undefined) ??
    (typeof detail.error === "string" ? detail.error : undefined);

  const primary =
    typeof localized === "string" && localized.trim()
      ? localized.trim()
      : fallback;

  const lines = [primary];

  const stage = stageLabel(detail.stage, ar);
  if (stage) lines.push(stage);

  const detected = slotLabel(detail.detected_slot, ar);
  if (detected && !primary.includes(String(detail.detected_slot ?? ""))) {
    lines.push(detected);
  }

  const fieldVal =
    typeof detail.field === "string" && detail.field.trim()
      ? detail.field.trim()
      : "";
  if (fieldVal) {
    lines.push((ar ? "الحقل: " : "Field: ") + fieldVal);
  }

  const reasonsRaw =
    detail["reasons_" + lang] ??
    detail["reason_" + lang] ??
    detail.reasons ??
    detail.reason ??
    detail.errors;
  const reasons = asStringList(reasonsRaw).filter(
    (r) => r && !primary.includes(r),
  );
  if (reasons.length === 1) {
    lines.push((ar ? "السبب: " : "Reason: ") + reasons[0]);
  } else if (reasons.length > 1) {
    lines.push(...reasons.slice(0, 5).map((r) => `• ${r}`));
  }

  const hintRaw =
    detail["hint_" + lang] ??
    detail["suggestion_" + lang] ??
    detail.hint ??
    detail.suggestion;
  const hints = asStringList(hintRaw).filter((h) => h && !primary.includes(h));
  if (hints.length) {
    lines.push((ar ? "اقتراح: " : "Hint: ") + hints.join(" "));
  }

  const code =
    typeof detail.code === "string" && detail.code.trim()
      ? detail.code.trim()
      : "";
  if (code && lines.length > 1) {
    lines.push((ar ? "رمز الخطأ: " : "Error code: ") + code);
  }

  return lines.join("\n");
}
