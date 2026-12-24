"use client";

import React, { useEffect, useState } from "react";

import { Desk } from "@/components/Desk";
import { useWorkspace } from "@/lib/workspace";
import { datasetLabel } from "@/lib/datasetLabel";

import { Bidi } from "@/components/BidiText";
import { apiFetch } from "@/lib/api";

import type { AiConfig, AiMode, CliBinary, Dataset } from "@/lib/types";

interface RatingRow {
  id: number;
  session_id: number;
  rating: number;
  description: string;
  student_name: string;
  advisor_name: string | null;
  topic: string;
  created_at: string;
}

interface OutboundAiLog {
  id: number;
  purpose: string;
  provider: string;
  pii_fields_stripped: string[];
  redacted_payload_preview: string;
  leak_check_passed: number;
  created_at: string;
}

export default function AdminPage() {
  const { user, ar, lang, busy, error, run } = useWorkspace("admin");
  const [index, select] = useState(0);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [selectedDs, setSelectedDs] = useState<number>(0);

  const [uploadMsg, setUploadMsg] = useState<{
    ok: boolean;
    text: string;
  } | null>(null);
  const [ratings, setRatings] = useState<RatingRow[]>([]);
  const [ratingAvg, setRatingAvg] = useState<number | null>(null);
  const [aiLogs, setAiLogs] = useState<OutboundAiLog[]>([]);
  const [aiConfig, setAiConfig] = useState<AiConfig | null>(null);
  const [aiKey, setAiKey] = useState("");

  const loadAll = async () => {
    const [dsRes, rRes, logRes, configRes] = await Promise.all([
      apiFetch<{ datasets: Dataset[] }>("/api/admin/datasets"),
      apiFetch<{
        summary: { average_rating: number | null };
        ratings: RatingRow[];
      }>("/api/admin/ratings"),
      apiFetch<{ logs: OutboundAiLog[] }>(
        "/api/admin/outbound-ai-logs?limit=25",
      ),
      apiFetch<AiConfig>("/api/admin/ai-config"),
    ]);
    setDatasets(dsRes.datasets);
    if (
      dsRes.datasets.length &&
      !dsRes.datasets.some((d) => d.id === selectedDs)
    ) {
      setSelectedDs(
        dsRes.datasets.find((d) => d.is_default)?.id ?? dsRes.datasets[0].id,
      );
    }
    setRatings(rRes.ratings);
    setRatingAvg(rRes.summary.average_rating);
    setAiLogs(logRes.logs);
    setAiConfig(configRes);
  };

  const [security, setSecurity] = useState<{
    standard: string;
    controls: { code: string; name: string; status: string; detail: string }[];
  } | null>(null);
  useEffect(() => {
    if (user)
      run(async () => {
        await loadAll();
        setSecurity(await apiFetch("/api/security/owasp-status"));
      });
  }, [user]);
  const ds = datasets.find((d) => d.id === selectedDs);
  const empty = ar ? "لا توجد سجلات بعد" : "No records yet";
  const controls = [
    "التحكم في الوصول",
    "إعدادات الأمان",
    "سلسلة توريد البرمجيات",
    "التشفير",
    "حقن الأوامر",
    "أمان التصميم",
    "المصادقة",
    "سلامة البيانات والبرمجيات",
    "السجلات والتنبيهات",
    "معالجة الاستثناءات",
  ];
  return (
    <Desk
      {...{ user, busy, error, index, select }}
      items={
        ar
          ? [
              "مصادر التسجيل",
              "تقييمات الإرشاد",
              "سجل الخصوصية",
              "ضوابط الأمان",
              "إعدادات وكيل الذكاء الاصطناعي وواجهة API",
            ]
          : [
              "Registration data",
              "Advisor feedback",
              "Privacy log",
              "Security controls",
              "AI Agent & API Config",
            ]
      }
    >
      {index === 0 && (
        <>
          <article className="stack">
            <label>
              {ar ? "مجموعة البيانات" : "Dataset"}
              <select
                value={selectedDs}
                onChange={(e) => {
                  setSelectedDs(+e.target.value);
                  setUploadMsg(null);
                }}
              >
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {datasetLabel(d, lang)}
                  </option>
                ))}
              </select>
            </label>
            {ds && (
              <div className="row">
                <bdi>{ds.term}</bdi>
                {ds.is_default ? (
                  <strong>
                    {ar ? "المجموعة الافتراضية" : "Default dataset"}
                  </strong>
                ) : (
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        await apiFetch(
                          "/api/admin/datasets/" + selectedDs + "/set-default",
                          { method: "POST" },
                        );
                        await loadAll();
                      })
                    }
                  >
                    {ar ? "تعيين كافتراضية" : "Set default"}
                  </button>
                )}
              </div>
            )}
            <details>
              <summary>{ar ? "إنشاء مجموعة جديدة" : "Create dataset"}</summary>
              <form
                className="stack"
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const body = JSON.stringify(
                    Object.fromEntries(new FormData(form)),
                  );
                  run(async () => {
                    const res = await apiFetch<{ id: number }>(
                      "/api/admin/datasets",
                      { method: "POST", body },
                    );
                    setSelectedDs(res.id);
                    setUploadMsg(null);
                    form.reset();
                    await loadAll();
                  });
                }}
              >
                {["label_ar", "label_en", "term"].map((name, i) => (
                  <label key={name}>
                    {
                      (ar
                        ? [
                            "الاسم بالعربية",
                            "الاسم بالإنجليزية",
                            "الفصل الدراسي",
                          ]
                        : ["Arabic name", "English name", "Term"])[i]
                    }
                    <input required name={name} dir={i ? "ltr" : "rtl"} />
                  </label>
                ))}
                <button className="primary" disabled={busy}>
                  {ar ? "إنشاء" : "Create"}
                </button>
              </form>
            </details>
          </article>
          <div>
            <em>
              {ar
                ? "دليل التسجيل في الجامعة الهاشمية مُضمّن على الخادم"
                : "The HU Registration Guide is bundled on the server"}
            </em>
          </div>
          {ds && (
            <article className="stack">
              <h2>{ar ? "رفع ملفات الجامعة" : "University files"}</h2>
              <p>
                {ar
                  ? "نتحقق من نوع الملف ثم محتواه قبل استبدال البيانات."
                  : "File type and contents are checked before records are replaced."}
              </p>
              {uploadMsg && <p role="status">{uploadMsg.text}</p>}
              {(["catalog", "timetable"] as const).map((slot) => (
                <form
                  key={ds.id + slot}
                  className="actions"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const form = e.currentTarget,
                      body = new FormData(form);
                    body.append("dataset_id", String(ds.id));
                    setUploadMsg(null);
                    run(async () => {
                      const res = await apiFetch<{
                        records_loaded: number;
                        warnings: string[];
                      }>("/api/admin/upload/" + slot, { method: "POST", body });
                      setUploadMsg({
                        ok: true,
                        text:
                          (ar ? "عدد السجلات المحمّلة " : "Records loaded ") +
                          res.records_loaded +
                          " " +
                          (res.warnings ?? []).join(" "),
                      });
                      form.reset();
                      await loadAll();
                    });
                  }}
                >
                  <label>
                    {slot === "catalog"
                      ? ar
                        ? "دليل المواد"
                        : "Catalog"
                      : ar
                        ? "جدول الشعب"
                        : "Timetable"}{" "}
                    · {slot === "catalog" ? ds.course_count : ds.section_count}
                    <small>
                      <Bidi>{ds[`${slot}_filename`] || `${slot}.csv`}</Bidi>
                    </small>
                    <input required type="file" name="file" accept=".csv" />
                  </label>
                  <button disabled={busy}>{ar ? "رفع" : "Upload"}</button>
                </form>
              ))}
            </article>
          )}
        </>
      )}
      {index === 1 && (
        <>
          <h2>
            {ar ? "متوسط التقييم" : "Average rating"}{" "}
            <Bidi>{ratingAvg ?? "—"} / 5</Bidi>
          </h2>
          {!ratings.length && empty}
          {ratings.map((r) => (
            <article key={r.id}>
              <div className="row">
                <strong>
                  <bdi>{r.advisor_name}</bdi>
                </strong>
                <Bidi>{r.rating}/5</Bidi>
              </div>
              <p dir="auto">{r.description}</p>
              <small>
                <bdi>{r.topic}</bdi> · <Bidi>{r.created_at}</Bidi>
              </small>
            </article>
          ))}
        </>
      )}
      {index === 2 && (
        <>
          {!aiLogs.length && empty}
          {aiLogs.map((l) => (
            <article key={l.id}>
              <details>
                <summary>
                  <Bidi>
                    #{l.id} · {l.provider}
                  </Bidi>{" "}
                  ·{" "}
                  {l.leak_check_passed
                    ? ar
                      ? "اجتاز فحص الخصوصية"
                      : "Privacy check passed"
                    : ar
                      ? "فشل فحص الخصوصية"
                      : "Privacy check failed"}
                </summary>
                <small>
                  <Bidi>
                    {l.created_at} · {l.purpose}
                  </Bidi>
                </small>
                <p>
                  {ar ? "الحقول المحذوفة" : "Removed fields"}{" "}
                  <Bidi>{l.pii_fields_stripped.join(", ") || "—"}</Bidi>
                </p>
                <pre dir="auto">{l.redacted_payload_preview}</pre>
              </details>
            </article>
          ))}
        </>
      )}
      {index === 3 && security && (
        <>
          <p>
            <Bidi>{security.standard}</Bidi> ·{" "}
            {ar
              ? "قائمة بالضوابط الموثقة وليست فحصًا مباشرًا"
              : "Documented controls, not a live scan"}
          </p>
          {security.controls.map((c) => (
            <article key={c.code}>
              <details>
                <summary>
                  <Bidi>{c.code}</Bidi>{" "}
                  {ar ? controls[Number(c.code.slice(1)) - 1] : c.name} ·{" "}
                  {ar && c.status === "implemented" ? "مطبّق" : c.status}
                </summary>
                <p dir="ltr">{c.detail}</p>
              </details>
            </article>
          ))}
        </>
      )}
      {index === 4 && aiConfig && (
        <article className="stack">
          <p>
            {ar
              ? "اختر وكيل الذكاء الاصطناعي أو مزود واجهة برمجة التطبيقات للخادم."
              : "Choose the server AI agent or API provider."}
          </p>
          <label>
            {ar ? "وضع الذكاء الاصطناعي" : "AI mode"}
            <select
              value={aiConfig.mode}
              onChange={(e) =>
                setAiConfig({ ...aiConfig, mode: e.target.value as AiMode })
              }
            >
              {[
                ["local_binary", "Local binary"],
                ["cli_agent", "CLI agent"],
                ["gemini", "Gemini API"],
                ["claude", "Claude API"],
                ["codex", "Codex API"],
              ].map(([value, label]) => (
                <option value={value} key={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            {ar ? "الملف التنفيذي المحلي" : "Local CLI binary"}
            <select
              value={aiConfig.cli_binary}
              onChange={(e) =>
                setAiConfig({ ...aiConfig, cli_binary: e.target.value as CliBinary })
              }
            >
              {(["codex", "gemini", "claude"] as CliBinary[]).map((binary) => (
                <option value={binary} key={binary}>{binary}</option>
              ))}
            </select>
          </label>
          <small>
            {ar ? "المتوفر: " : "Detected: "}
            {aiConfig.detected_cli_binaries.join(", ") || (ar ? "لا يوجد" : "none")}
          </small>
          <label>
            {ar ? "النموذج" : "Model"}
            <input value={aiConfig.model} onChange={(e) => setAiConfig({ ...aiConfig, model: e.target.value })} />
          </label>
          <label>
            {ar ? "الرابط الأساسي" : "Base URL"}
            <input dir="ltr" value={aiConfig.base_url} onChange={(e) => setAiConfig({ ...aiConfig, base_url: e.target.value })} />
          </label>
          <label>
            {ar ? "مفتاح API" : "API key"}
            <input
              dir="ltr"
              type="password"
              value={aiKey}
              placeholder={aiConfig.has_api_key ? (ar ? "مفتاح محفوظ (اتركه دون تغيير)" : "Key saved (leave blank to keep)") : undefined}
              onChange={(e) => setAiKey(e.target.value)}
            />
          </label>
          <button
            className="primary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                const updated = await apiFetch<AiConfig>("/api/admin/ai-config", {
                  method: "PUT",
                  body: JSON.stringify({ ...aiConfig, ...(aiKey ? { api_key: aiKey } : {}) }),
                });
                setAiConfig(updated);
                setAiKey("");
              })
            }
          >
            {ar ? "حفظ الإعدادات" : "Save configuration"}
          </button>
        </article>
      )}
    </Desk>
  );
}
