"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { CheckCircle2, FileUp, ShieldAlert, Star, ShieldCheck, Plus } from "lucide-react";
import { datasetLabel } from "@/lib/datasetLabel";
import { Navbar } from "@/components/Navbar";
import { Bidi } from "@/components/BidiText";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { Dataset, User } from "@/lib/types";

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
  const { lang } = useI18n();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [selectedDs, setSelectedDs] = useState<number>(1);
  const [newDsName, setNewDsName] = useState("");
  const [uploadMsg, setUploadMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [ratings, setRatings] = useState<RatingRow[]>([]);
  const [ratingAvg, setRatingAvg] = useState<number | null>(null);
  const [aiLogs, setAiLogs] = useState<OutboundAiLog[]>([]);

  const loadAll = async () => {
    const [dsRes, rRes, logRes] = await Promise.all([
      apiFetch<{ datasets: Dataset[] }>("/api/admin/datasets"),
      apiFetch<{ summary: { average_rating: number | null }; ratings: RatingRow[] }>("/api/admin/ratings"),
      apiFetch<{ logs: OutboundAiLog[] }>("/api/admin/outbound-ai-logs?limit=25"),
    ]);
    setDatasets(dsRes.datasets);
    if (dsRes.datasets.length && !dsRes.datasets.some((d) => d.id === selectedDs)) {
      setSelectedDs(dsRes.datasets[0].id);
    }
    setRatings(rRes.ratings);
    setRatingAvg(rRes.summary.average_rating);
    setAiLogs(logRes.logs);
  };

  useEffect(() => {
    apiFetch<{ user: User }>("/api/auth/me")
      .then((res) => {
        if (res.user.role !== "admin") {
          router.push("/");
          return;
        }
        setUser(res.user);
        loadAll();
      })
      .catch(() => router.push("/"));
  }, []);

  const handleUpload = async (slot: "catalog" | "timetable" | "guide", file: File | null) => {
    if (!file) return;
    setUploadMsg(null);
    const fd = new FormData();
    fd.append("dataset_id", String(selectedDs));
    fd.append("file", file);
    try {
      const res = await apiFetch<{ records_loaded: number; filename: string; warnings: string[] }>(
        `/api/admin/upload/${slot}`,
        { method: "POST", body: fd }
      );
      setUploadMsg({
        ok: true,
        text: `${slot.toUpperCase()} uploaded (${res.filename}): ${res.records_loaded} records loaded.${
          res.warnings.length ? " Warnings: " + res.warnings.join("; ") : ""
        }`,
      });
      await loadAll();
    } catch (err) {
      setUploadMsg({
        ok: false,
        text: err instanceof Error ? err.message : "Upload rejected",
      });
    }
  };

  const createDataset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newDsName.trim()) return;
    const res = await apiFetch<{ id: number }>("/api/admin/datasets", {
      method: "POST",
      body: JSON.stringify({ label_en: newDsName.trim(), label_ar: newDsName.trim() }),
    });
    setNewDsName("");
    setSelectedDs(res.id);
    await loadAll();
  };

  if (!user) return null;

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar user={user} />
      <main className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="workspace-title">
            <h2 className="text-xl font-bold">{lang === "ar" ? "لوحة مشرف التسجيل" : "Registration administration"}</h2>
            <p className="text-xs text-[var(--ink-muted)]">
              {lang === "ar"
                ? "اختر مجموعة البيانات قبل رفع الملفات، ثم راجع تقييمات الإرشاد وسجل الخصوصية."
                : "Choose a dataset before uploading files. Review advisor feedback and privacy checks below."}
            </p>
          </div>
          <form onSubmit={createDataset} className="max-w-full flex flex-wrap items-center gap-2">
            <input
              className="input-field"
              placeholder={lang === "ar" ? "مجموعة بيانات جديدة..." : "New dataset label..."}
              value={newDsName}
              onChange={(e) => setNewDsName(e.target.value)}
            />
            <button type="submit" className="btn-primary inline-flex items-center gap-1 px-3 py-2 text-xs font-medium">
              <Plus className="w-3.5 h-3.5" />
              {lang === "ar" ? "إنشاء" : "Create"}
            </button>
          </form>
        </div>

        {/* Datasets & 2-stage uploads */}
        <section className="card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-sm font-bold">{lang === "ar" ? "بيانات التسجيل" : "Registration datasets"}</h3>
            <select
              className="input-field"
              value={selectedDs}
              onChange={(e) => setSelectedDs(Number(e.target.value))}
            >
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {`\u2066#${d.id}\u2069`} — {datasetLabel(d, lang)} {d.is_default ? (lang === "ar" ? "(افتراضي)" : "(default)") : ""}
                </option>
              ))}
            </select>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            {datasets.map((d) => (
              <div
                key={d.id}
                className={`rounded-lg border p-3 text-xs space-y-1 ${
                  d.id === selectedDs ? "border-[var(--accent)] bg-[var(--accent-soft)]/50" : "border-[var(--border)]"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between">
                  <span className="font-semibold">{datasetLabel(d, lang)}</span>
                  {d.is_default ? (
                    <span className="rounded bg-[var(--ok-soft)] px-2 py-0.5 text-[10px] text-[var(--ok)]">{lang === "ar" ? "افتراضي" : "Default"}</span>
                  ) : (
                    <button
                      type="button"
                      onClick={async () => {
                        await apiFetch(`/api/admin/datasets/${d.id}/set-default`, { method: "POST" });
                        loadAll();
                      }}
                      className="text-[11px] underline text-[var(--ink-secondary)]"
                    >
                      {lang === "ar" ? "تعيين كافتراضي" : "Set default"}
                    </button>
                  )}
                </div>
                <div className="text-[var(--ink-muted)] flex flex-wrap gap-3">
                  <span>{lang === "ar" ? "المواد" : "Courses"} <Bidi>{d.course_count}</Bidi></span>
                  <span>{lang === "ar" ? "الشعب" : "Sections"} <Bidi>{d.section_count}</Bidi></span>
                  <span>{lang === "ar" ? "مواد الدليل" : "Articles"} <Bidi>{d.article_count}</Bidi></span>
                  <span>{lang === "ar" ? "المقاعد" : "Seats"} {d.has_seats ? (lang === "ar" ? "متوفرة" : "included") : (lang === "ar" ? "غير محددة" : "unknown")}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            {(["catalog", "timetable", "guide"] as const).map((slot) => (
              <label
                key={slot}
                className="flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-[var(--border-strong)] bg-[var(--surface-subtle)] p-4 text-center cursor-pointer hover:border-[var(--accent)] transition"
              >
                <FileUp className="w-5 h-5 text-[var(--ink-secondary)]" />
                <span className="text-xs font-semibold">
                  {slot === "catalog"
                    ? lang === "ar" ? "رفع دليل المواد (catalog.csv)" : "Upload Catalog (CSV)"
                    : slot === "timetable"
                    ? lang === "ar" ? "رفع الجدول الدراسي (timetable.csv)" : "Upload Timetable (CSV)"
                    : lang === "ar" ? "رفع دليل التسجيل (guide.md)" : "Upload Guide (Markdown)"}
                </span>
                <span className="text-[11px] text-[var(--ink-muted)]">
                  {lang === "ar" ? "اختر ملفًا للتحقق منه" : "Choose a file to validate"}
                </span>
                <input
                  type="file"
                  className="sr-only"
                  onChange={(e) => {
                    handleUpload(slot, e.target.files?.[0] || null);
                    e.target.value = "";
                  }}
                />
              </label>
            ))}
          </div>

          {uploadMsg && (
            <div
              className={`flex items-start gap-2 rounded-lg border p-3 text-xs ${
                uploadMsg.ok
                  ? "border-[var(--ok-border)] bg-[var(--ok-soft)] text-[var(--ok)]"
                  : "border-[var(--danger-border)] bg-[var(--danger-soft)] text-[var(--danger)]"
              }`}
            >
              {uploadMsg.ok ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <ShieldAlert className="w-4 h-4 shrink-0" />}
              <span>{uploadMsg.text}</span>
            </div>
          )}
        </section>

        {/* Advisor Ratings & Student Written Feedback */}
        <section className="card p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between">
            <h3 className="text-sm font-bold">{lang === "ar" ? "تقييمات جلسات الإرشاد والملاحظات" : "Advisor feedback"}</h3>
            {ratingAvg !== null && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[var(--warn-soft)] px-3 py-1 text-xs font-semibold text-[var(--warn)]">
                <Star className="w-3.5 h-3.5 fill-current" /> {ratingAvg} / 5
              </span>
            )}
          </div>
          {ratings.length === 0 ? (
            <p className="text-xs text-[var(--ink-muted)]">{lang === "ar" ? "لا توجد تقييمات بعد." : "No ratings submitted yet."}</p>
          ) : (
            <div className="divide-y divide-[var(--border)]">
              {ratings.map((r) => (
                <div key={r.id} className="py-3 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold">
                      {r.student_name} → {r.advisor_name || "Advisor"}
                    </span>
                    <span className="text-[var(--warn)] font-semibold">{"★".repeat(r.rating)}{"☆".repeat(5 - r.rating)}</span>
                  </div>
                  <p className="text-[var(--ink-secondary)]">{r.description || "—"}</p>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Privacy checks */}
        <section className="card p-5 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-[var(--ok)]" />
            <h3 className="text-sm font-bold">
              {lang === "ar" ? "سجل حجب البيانات الشخصية قبل الذكاء الاصطناعي" : "Privacy checks"}
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-[var(--surface-subtle)] text-[var(--ink-secondary)]">
                <tr>
                  <th className="p-2 text-start">{lang === "ar" ? "الرقم" : "ID"}</th>
                  <th className="p-2 text-start">{lang === "ar" ? "الغرض" : "Purpose"}</th>
                  <th className="p-2 text-start">{lang === "ar" ? "المزوّد" : "Provider"}</th>
                  <th className="p-2 text-start">{lang === "ar" ? "الحقول المحجوبة" : "Stripped Fields"}</th>
                  <th className="p-2 text-start">{lang === "ar" ? "فحص الخصوصية" : "Leak Check"}</th>
                  <th className="p-2 text-start">{lang === "ar" ? "النص بعد الحجب" : "Redacted Payload Preview"}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {aiLogs.map((l) => (
                  <tr key={l.id}>
                    <td className="p-2"><Bidi>{l.id}</Bidi></td>
                    <td className="p-2 font-medium">{l.purpose}</td>
                    <td className="p-2"><Bidi>{l.provider}</Bidi></td>
                    <td className="p-2">{l.pii_fields_stripped.join(", ") || "none"}</td>
                    <td className="p-2">
                      {l.leak_check_passed ? (
                        <span className="text-[var(--ok)] font-semibold">{lang === "ar" ? "سليم" : "Passed"}</span>
                      ) : (
                        <span className="text-[var(--danger)] font-semibold">{lang === "ar" ? "للمراجعة" : "Review"}</span>
                      )}
                    </td>
                    <td className="p-2 max-w-md truncate text-[var(--ink-muted)]" dir="ltr">
                      {l.redacted_payload_preview}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}
