"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { CheckCircle2, Lock, MessageSquare } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { Bidi } from "@/components/BidiText";
import { ChatPanel } from "@/components/ChatPanel";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { ChatSession, User } from "@/lib/types";

interface AdvisorReview {
  id: number;
  student_alias: string;
  requested_credits: number;
  reason: string;
  status: string;
  student_gpa: number | null;
  student_standing: string | null;
}

export default function AdvisorPage() {
  const { lang, t } = useI18n();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [active, setActive] = useState<ChatSession | null>(null);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [reviews, setReviews] = useState<AdvisorReview[]>([]);
  const [error, setError] = useState("");

  const loadAll = async () => {
    const [sRes, rRes] = await Promise.all([
      apiFetch<{ active_session: ChatSession | null; sessions: ChatSession[] }>("/api/advisor/sessions"),
      apiFetch<{ reviews: AdvisorReview[] }>("/api/advisor/reviews"),
    ]);
    setActive(sRes.active_session);
    setSessions(sRes.sessions);
    setReviews(rRes.reviews);
  };

  useEffect(() => {
    let disposed = false;
    let timer: number | undefined;

    const initialize = async () => {
      try {
        const res = await apiFetch<{ user: User }>("/api/auth/me");
        if (disposed) return;
        if (res.user.role !== "advisor") {
          router.push("/");
          return;
        }
        setUser(res.user);
        await loadAll();
        if (!disposed) timer = window.setInterval(loadAll, 5000);
      } catch {
        if (!disposed) router.push("/");
      }
    };

    initialize();
    return () => {
      disposed = true;
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [router]);

  const accept = async (sid: number) => {
    setError("");
    try {
      await apiFetch(`/api/advisor/sessions/${sid}/accept`, { method: "POST" });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not accept session");
    }
  };

  const complete = async (sid: number) => {
    setError("");
    await apiFetch(`/api/advisor/sessions/${sid}/complete`, { method: "POST" });
    await loadAll();
  };

  const decideReview = async (rid: number, decision: "approved" | "rejected") => {
    setError("");
    try {
      await apiFetch(`/api/advisor/reviews/${rid}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed");
    }
  };

  if (!user) return null;

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar user={user} />

      <main className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 space-y-5">
        <div className="workspace-title">
          <h2>{lang === "ar" ? "جلسات الإرشاد" : "Advising sessions"}</h2>
          <p>{t("advisorNoUpload")}</p>
        </div>

        {error && (
          <div className="rounded-lg border border-[var(--danger-border)] bg-[var(--danger-soft)] p-3 text-xs text-[var(--danger)]">
            {error}
          </div>
        )}

        <div className="grid gap-5 lg:grid-cols-12">
          {/* Waiting Queue */}
          <section className="queue lg:col-span-4 card p-5 space-y-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <MessageSquare className="w-4 h-4" />
              {lang === "ar" ? "قائمة انتظار الطلبة" : "Student queue"}
            </h3>
            <div className="space-y-2">
              {sessions.length === 0 && (
                <p className="text-xs text-[var(--ink-muted)]">{lang === "ar" ? "لا توجد طلبات حالياً." : "No sessions yet."}</p>
              )}
              {sessions.map((s) => (
                <div key={s.id} className="rounded-lg border border-[var(--border)] p-3 text-xs space-y-2">
                  <div className="flex flex-wrap gap-2 items-center justify-between">
                    <span className="font-semibold">
                      {s.student?.name_shared && s.student?.full_name
                        ? s.student.full_name
                        : <bdi>{s.student?.anonymous_alias || `Session #${s.id}`}</bdi>}
                    </span>
                    <span className="rounded-full bg-[var(--surface-subtle)] px-2 py-0.5 text-[10px]">{lang === "ar" ? ({ waiting: "بانتظار القبول", active: "نشطة", completed: "منتهية" })[s.status] : s.status}</span>
                  </div>
                  <div className="text-[var(--ink-muted)]">{s.topic || "—"}</div>
                  <div className="flex gap-2 text-[10px]">
                    <span className={s.share_name_consent ? "text-[var(--ok)]" : "text-[var(--ink-muted)]"}>
                      {lang === "ar" ? "الاسم" : "Name"} { s.share_name_consent ? (lang === "ar" ? "متاح" : "shared") : (lang === "ar" ? "مخفي" : "hidden") }
                    </span>
                    <span className={s.share_grades_consent ? "text-[var(--ok)]" : "text-[var(--ink-muted)]"}>
                      {lang === "ar" ? "العلامات" : "Grades"} { s.share_grades_consent ? (lang === "ar" ? "متاح" : "shared") : (lang === "ar" ? "مخفي" : "hidden") }
                    </span>
                  </div>
                  {s.status === "waiting" && (
                    <button
                      type="button"
                      disabled={Boolean(active)}
                      onClick={() => accept(s.id)}
                      className="btn-primary w-full py-1.5 text-xs font-semibold"
                    >
                      {t("acceptSession")}
                    </button>
                  )}
                </div>
              ))}
            </div>
          </section>

          {/* Active 1-on-1 Session */}
          <section className="lg:col-span-8 card p-5 space-y-4">
            {!active ? (
              <div className="empty-session text-center py-12 text-sm text-[var(--ink-muted)]">
                {lang === "ar"
                  ? "اقبل طلب طالب من قائمة الانتظار لبدء محادثة خاصة."
                  : "Accept a student from the queue to start a private conversation."}
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold">
                      {lang === "ar" ? "الجلسة النشطة" : "Active session"} <Bidi>#{active.id}</Bidi> —{" "}
                      {active.student?.name_shared && active.student?.full_name
                        ? active.student.full_name
                        : active.student?.anonymous_alias}
                    </h3>
                    <div className="text-[11px] text-[var(--ink-muted)]">{active.topic}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => complete(active.id)}
                    className="btn-primary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    {t("completeSession")}
                  </button>
                </div>

                {/* Consent-filtered student grades panel */}
                {active.student?.grades_shared && active.student.academic_summary ? (
                  <div className="rounded-lg border border-[var(--ok-border)] bg-[var(--ok-soft)]/50 p-3 text-xs space-y-2">
                    <div className="font-semibold text-[var(--ok)]">
                      {lang === "ar" ? "البيانات الأكاديمية (بموافقة الطالب):" : "Academic Summary (Student Consented):"}{" "}
                      GPA <Bidi>{active.student.academic_summary.gpa.toFixed(2)}</Bidi> •{" "}
                      {active.student.academic_summary.completed_hours} hrs
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {active.student.academic_summary.courses.map((c, i) => (
                        <span key={i} className="rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-0.5 text-[10px]">
                          <Bidi>{c.code}</Bidi>: <Bidi className="font-bold">{c.grade || c.status}</Bidi>
                        </span>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="flex items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-3 text-xs text-[var(--ink-muted)]">
                    <Lock className="w-3.5 h-3.5 shrink-0" />
                    <span>
                      {lang === "ar"
                        ? "لم يوافق الطالب على مشاركة العلامات والمواد."
                        : "Student has not consented to share subject grades."}
                    </span>
                  </div>
                )}

                <ChatPanel sessionId={active.id} sessionStatus={active.status} currentRole="advisor" />
              </>
            )}
          </section>
        </div>

        {/* >18 Credit Overload Review Requests */}
        <section className="card p-5 space-y-3">
          <h3 className="text-sm font-bold">{lang === "ar" ? "طلبات مراجعة العبء (> 18 ساعة)" : "Credit overload requests"}</h3>
          {reviews.length === 0 ? (
            <p className="text-xs text-[var(--ink-muted)]">{lang === "ar" ? "لا توجد طلبات مراجعة." : "No review requests."}</p>
          ) : (
            <div className="grid gap-2.5 sm:grid-cols-2">
              {reviews.map((r) => (
                <div key={r.id} className="rounded-lg border border-[var(--border)] p-3 text-xs space-y-2">
                  <div className="flex justify-between font-semibold">
                    <span>{r.student_alias}</span>
                    <span>{r.requested_credits} cr • GPA {r.student_gpa ?? "—"}</span>
                  </div>
                  <p className="text-[var(--ink-secondary)]">{r.reason || "—"}</p>
                  {r.status === "pending" ? (
                    <div className="flex gap-2">
                      <button type="button" onClick={() => decideReview(r.id, "approved")} className="btn-primary px-3 py-1 text-xs">
                        Approve
                      </button>
                      <button type="button" onClick={() => decideReview(r.id, "rejected")} className="btn-secondary px-3 py-1 text-xs text-[var(--danger)]">
                        Reject
                      </button>
                    </div>
                  ) : (
                    <span className="font-semibold text-[var(--ink-muted)]">Status: {r.status}</span>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
