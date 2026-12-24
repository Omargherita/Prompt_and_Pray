"use client";
import { Timestamp } from "@/components/Timestamp";
import { useEffect, useState } from "react";
import { apiFetch, errorText, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { AiConfig, AiMode, CliBinary } from "@/lib/types";

const path = "/api/admin/ai-config";
const binaries: CliBinary[] = ["codex", "gemini", "claude"];
const providers: AiMode[] = ["gemini", "claude", "codex"];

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
  const installed = (binary: CliBinary) => detected_cli_binaries[binary];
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
            value={mode}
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
            <option value="local_binary">
              {ar ? "معالجة محلية" : "Local processing"}
            </option>
            <option value="cli_agent">
              {ar ? "وكيل سطر الأوامر المحلي" : "Local CLI agent"}
            </option>
            {providers.map((p) => (
              <option key={p} value={p}>
                {p[0].toUpperCase() + p.slice(1)} API
              </option>
            ))}
          </select>
        </label>
        {mode === "cli_agent" && (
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
              {binaries.map((b) => (
                <option key={b} value={b}>
                  {b} ·{" "}
                  {installed(b)
                    ? ar
                      ? "متاح"
                      : "Detected"
                    : ar
                      ? "غير متاح"
                      : "Not detected"}
                </option>
              ))}
            </select>
          </label>
        )}
        {mode !== "local_binary" && (
          <label>
            {ar ? "النموذج" : "Model"}
            <input
              disabled={saving}
              dir="ltr"
              value={model}
              onChange={(e) => setConfig({ ...config, model: e.target.value })}
            />
          </label>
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
