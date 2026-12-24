"use client";
import { Timestamp } from "@/components/Timestamp";
import { useEffect, useState } from "react";
import { apiFetch, errorText, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type {
  AiConfig,
  AiMode,
  CliBinary,
  DetectedCliBinary,
} from "@/lib/types";

const path = "/api/admin/ai-config";
const fallbackBinaries = [
  "codex",
  "gemini",
  "claude",
  "t3",
  "t3-code",
  "agy",
  "opencode",
  "aider",
];
const providers: AiMode[] = ["gemini", "claude", "codex"];

function normalizeDetected(
  raw: AiConfig["detected_cli_binaries"] | undefined,
): DetectedCliBinary[] {
  if (Array.isArray(raw)) {
    return raw.map((item) => ({
      name: String(item.name),
      installed: Boolean(item.installed),
      path: item.path ?? null,
    }));
  }
  if (raw && typeof raw === "object") {
    return Object.entries(raw).map(([name, installed]) => ({
      name,
      installed: Boolean(installed),
      path: null,
    }));
  }
  return fallbackBinaries.map((name) => ({
    name,
    installed: false,
    path: null,
  }));
}

export function AiSettings() {
  const { lang } = useI18n(),
    ar = lang === "ar";
  const [config, setConfig] = useState<AiConfig | null>(null);
  const [original, setOriginal] = useState<AiConfig | null>(null);
  const [key, setKey] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [retry, setRetry] = useState(0);
  const [models, setModels] = useState<{ id: string; label: string }[]>([]);
  const [modelsSource, setModelsSource] = useState<"live" | "fallback" | null>(
    null,
  );
  const [fetchingModels, setFetchingModels] = useState(false);
  const [modelsError, setModelsError] = useState("");
  const fetchAvailableModels = async (
    targetMode: AiMode,
    targetCli: CliBinary,
    targetBaseUrl: string,
    targetKey: string,
    signal?: AbortSignal,
  ) => {
    if (targetMode === "local_binary") {
      setModels([]);
      setModelsSource(null);
      setModelsError("");
      setFetchingModels(false);
      return;
    }
    setFetchingModels(true);
    setModelsError("");
    const timeoutController = new AbortController();
    let timedOut = false;
    const timer = window.setTimeout(() => {
      timedOut = true;
      timeoutController.abort();
    }, 15000);
    const onParentAbort = () => timeoutController.abort();
    if (signal) {
      if (signal.aborted) {
        window.clearTimeout(timer);
        setFetchingModels(false);
        return;
      }
      signal.addEventListener("abort", onParentAbort, { once: true });
    }
    try {
      const res = await apiFetch<{
        provider: string;
        source: "live" | "fallback";
        models: { id: string; label: string }[];
      }>("/api/admin/ai-models", {
        method: "POST",
        signal: timeoutController.signal,
        body: JSON.stringify({
          mode: targetMode,
          cli_binary: targetCli,
          ...(targetBaseUrl.trim() ? { base_url: targetBaseUrl.trim() } : {}),
          ...(targetKey.trim() ? { api_key: targetKey.trim() } : {}),
        }),
      });
      if (!signal?.aborted) {
        setModels(res.models ?? []);
        setModelsSource(res.source ?? null);
      }
    } catch (e) {
      if (!signal?.aborted) {
        setModels([]);
        setModelsSource(null);
        setModelsError(
          timedOut
            ? ar
              ? "انتهت مهلة جلب النماذج (15 ثانية). تحقق من الوكيل المحلي أو أدخل اسم النموذج يدويًا."
              : "Fetching models timed out (15s). Check the local agent or enter a model ID manually."
            : errorText(e, lang),
        );
      }
    } finally {
      window.clearTimeout(timer);
      signal?.removeEventListener("abort", onParentAbort);
      if (!signal?.aborted) setFetchingModels(false);
    }
  };
  useEffect(() => {
    const controller = new AbortController();
    apiFetch<AiConfig>(path, { signal: controller.signal, cache: "no-store" })
      .then((data) => {
        setConfig(data);
        setOriginal(data);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e);
      });
    return () => controller.abort();
  }, [retry]);
  useEffect(() => {
    if (!config || config.mode === "local_binary") {
      setModels([]);
      setModelsSource(null);
      setModelsError("");
      setFetchingModels(false);
      return;
    }
    const controller = new AbortController();
    fetchAvailableModels(
      config.mode,
      config.cli_binary,
      config.base_url,
      key,
      controller.signal,
    );
    return () => controller.abort();
  }, [config?.mode, config?.cli_binary]);
  const failure =
    error instanceof ApiError && error.status === 404
      ? ar
        ? "إعدادات الذكاء الاصطناعي غير متاحة على الخادم بعد."
        : "AI settings are unavailable on this server."
      : errorText(error, lang);
  if (!config)
    return error ? (
      <article className="stack">
        <p role="alert">{failure}</p>
        <button
          onClick={() => {
            setError(null);
            setRetry((r) => r + 1);
          }}
        >
          {ar ? "إعادة المحاولة" : "Retry"}
        </button>
      </article>
    ) : (
      <small role="status">
        {ar ? "جارٍ تحميل الإعدادات…" : "Loading settings…"}
      </small>
    );
  const {
    mode,
    cli_binary,
    model,
    base_url,
    has_api_key,
    detected_cli_binaries,
  } = config;
  const remote = providers.includes(mode);
  const detectedList = normalizeDetected(detected_cli_binaries);
  const optionsList = detectedList.some((d) => d.name === cli_binary)
    ? detectedList
    : [
        ...detectedList,
        ...(cli_binary
          ? [{ name: cli_binary, installed: false, path: null }]
          : []),
      ];
  const selectedAgent =
    optionsList.find((d) => d.name === cli_binary) ?? optionsList[0];
  const installed = (binary: CliBinary) =>
    Boolean(optionsList.find((d) => d.name === binary)?.installed);
  const changedDestination =
    remote &&
    has_api_key &&
    (original?.mode !== mode || original?.base_url !== base_url.trim());
  return (
    <article>
      <form
        className="stack"
        onChange={() => {
          setSaved(false);
          setError(null);
        }}
        onSubmit={async (e) => {
          e.preventDefault();
          if (saving) return;
          setSaving(true);
          setSaved(false);
          setError(null);
          try {
            const updated = await apiFetch<AiConfig>(path, {
              method: "PUT",
              body: JSON.stringify({
                mode,
                cli_binary,
                model: model.trim(),
                base_url: base_url.trim(),
                ...(remote && key.trim() ? { api_key: key.trim() } : {}),
              }),
            });
            setKey("");
            setSaved(true);
            setOriginal(updated);
            setConfig(updated);
          } catch (e) {
            setError(e);
          } finally {
            setSaving(false);
          }
        }}
      >
        <label>
          {ar ? "طريقة التشغيل" : "AI mode"}
          <select
            disabled={saving}
            value={mode || "cli_agent"}
            onChange={(e) => {
              setKey("");
              setConfig({
                ...config,
                mode: e.target.value as AiMode,
                model: "",
                base_url: "",
              });
            }}
          >
            <option value="cli_agent">
              {ar ? "وكيل سطر الأوامر المحلي" : "Local CLI agent"}
            </option>
            <option value="local_binary">
              {ar ? "معالجة محلية" : "Local processing"}
            </option>
            {providers.map((p) => (
              <option key={p} value={p}>
                {p[0].toUpperCase() + p.slice(1)} API
              </option>
            ))}
          </select>
        </label>
        {mode === "cli_agent" && (
          <div className="stack">
            <label>
              {ar ? "الوكيل المحلي" : "Local agent"}
              <select
                disabled={saving}
                value={cli_binary}
                onChange={(e) =>
                  setConfig({
                    ...config,
                    cli_binary: e.target.value as CliBinary,
                    model: "",
                  })
                }
              >
                {optionsList.map((b) => (
                  <option
                    key={b.name}
                    value={b.name}
                    title={b.path || undefined}
                  >
                    {b.name} ·{" "}
                    {b.installed
                      ? ar
                        ? "مثبّت"
                        : "Installed"
                      : ar
                        ? "غير موجود"
                        : "Not found"}
                  </option>
                ))}
              </select>
            </label>
            {selectedAgent && (
              <div
                className="row"
                title={selectedAgent.path || undefined}
              >
                <em>
                  {selectedAgent.installed
                    ? ar
                      ? "مثبّت"
                      : "Installed"
                    : ar
                      ? "غير موجود"
                      : "Not found"}
                </em>
                <small dir="ltr">
                  {selectedAgent.path ||
                    (ar ? "لم يُعثر على المسار على الخادم" : "Binary not found on server PATH")}
                </small>
              </div>
            )}
          </div>
        )}
        {mode !== "local_binary" && (
          <div className="stack">
            <div className="row">
              <strong>{ar ? "النموذج" : "Model"}</strong>
              <div className="actions">
                {modelsSource && (
                  <em>
                    {modelsSource === "live"
                      ? ar
                        ? "قائمة مباشرة"
                        : "Live"
                      : ar
                        ? "قائمة افتراضية"
                        : "Fallback"}
                  </em>
                )}
                <button
                  type="button"
                  disabled={saving || fetchingModels}
                  onClick={() =>
                    fetchAvailableModels(mode, cli_binary, base_url, key)
                  }
                >
                  {fetchingModels
                    ? ar
                      ? "جارٍ الجلب…"
                      : "Fetching…"
                    : ar
                      ? "جلب النماذج"
                      : "Fetch Models"}
                </button>
              </div>
            </div>
            {models.length > 0 && (
              <label>
                {ar ? "اختر من النماذج المتاحة" : "Choose an available model"}
                <select
                  disabled={saving || fetchingModels}
                  value={models.some((m) => m.id === model) ? model : ""}
                  onChange={(e) => {
                    if (e.target.value) {
                      setConfig({ ...config, model: e.target.value });
                    }
                  }}
                >
                  <option value="">
                    {ar ? "— نموذج مخصص —" : "— Custom model —"}
                  </option>
                  {models.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label && m.label !== m.id
                        ? `${m.label} (${m.id})`
                        : m.id}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label>
              {ar ? "معرّف النموذج (أو مخصص)" : "Model ID (or custom)"}
              <input
                disabled={saving}
                dir="ltr"
                list="ai-models-datalist"
                placeholder={
                  models[0]?.id ||
                  (ar ? "أدخل اسم النموذج..." : "Enter model ID...")
                }
                value={model}
                onChange={(e) => setConfig({ ...config, model: e.target.value })}
              />
              <datalist id="ai-models-datalist">
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </datalist>
            </label>
            {modelsError && <small role="status">{modelsError}</small>}
          </div>
        )}
        {remote && (
          <>
            <label>
              {ar ? "الرابط الأساسي" : "Base URL"}
              <input
                disabled={saving}
                type="url"
                dir="ltr"
                value={base_url}
                onChange={(e) =>
                  setConfig({ ...config, base_url: e.target.value })
                }
              />
            </label>
            <label>
              {ar ? "مفتاح واجهة البرمجة" : "API key"}
              <input
                disabled={saving}
                type="password"
                required={changedDestination}
                autoComplete="new-password"
                dir="ltr"
                value={key}
                onChange={(e) => setKey(e.target.value)}
              />
            </label>
            {changedDestination ? (
              <small>
                {ar
                  ? "أدخل مفتاحًا جديدًا عند تغيير المزوّد أو الرابط."
                  : "Enter a new key when changing the provider or base URL."}
              </small>
            ) : (
              has_api_key && (
                <small>
                  {ar
                    ? "يوجد مفتاح محفوظ. اترك الحقل فارغًا للاحتفاظ به."
                    : "A key is saved. Leave blank to keep it."}
                </small>
              )
            )}
          </>
        )}
        {config.updated_at && (
          <small>
            {ar ? "آخر تحديث" : "Last updated"}{" "}
            <Timestamp value={config.updated_at} />
          </small>
        )}
        {error != null && <p role="alert">{failure}</p>}
        {saved && !saving && !error && (
          <p role="status">{ar ? "حُفظت الإعدادات" : "Configuration saved"}</p>
        )}
        <button
          disabled={saving || (mode === "cli_agent" && !installed(cli_binary))}
          className="primary"
        >
          {ar ? "حفظ الإعدادات" : "Save configuration"}
        </button>
      </form>
    </article>
  );
}
