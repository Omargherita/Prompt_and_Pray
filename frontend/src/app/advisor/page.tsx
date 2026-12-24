"use client";

import React, { useEffect, useState } from "react";

import { Desk } from "@/components/Desk";
import { useWorkspace } from "@/lib/workspace";

import { Bidi } from "@/components/BidiText";
import { ChatPanel } from "@/components/ChatPanel";
import { apiFetch } from "@/lib/api";

import type { ChatSession } from "@/lib/types";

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
  const { user, ar, t, busy, error, run } = useWorkspace("advisor");
  const [index, select] = useState(0);
  const [active, setActive] = useState<ChatSession | null>(null);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [reviews, setReviews] = useState<AdvisorReview[]>([]);
  const alias = (value?: string) =>
    ar ? value?.replace(/^Student #/, "طالب رقم ") : value;
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    if (!user || busy) return;
    const controller = new AbortController(),
      { signal } = controller;
    let timer: number;
    async function load() {
      try {
        const [queue, requests] = await Promise.all([
          apiFetch<{
            active_session: ChatSession | null;
            sessions: ChatSession[];
          }>("/api/advisor/sessions", { signal }),
          apiFetch<{ reviews: AdvisorReview[] }>("/api/advisor/reviews", {
            signal,
          }),
        ]);
        if (!signal.aborted) {
          setActive(queue.active_session);
          setSessions(queue.sessions);
          setReviews(requests.reviews);
          setOffline(false);
        }
      } catch {
        if (!signal.aborted) {
          setOffline(true);
          setActive(null);
          setSessions([]);
          setReviews([]);
        }
      } finally {
        if (!signal.aborted) timer = window.setTimeout(load, 4000);
      }
    }
    load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [user, busy]);
  function post(route: string, data?: object) {
    run(async () => {
      await apiFetch("/api/advisor/" + route, {
        method: "POST",
        body: JSON.stringify(data),
      });
    });
  }
  const queue = sessions.filter((s) => s.status === "waiting"),
    profile = active?.student,
    record = profile?.grades_shared ? profile.academic_summary : null;
  const empty = ar ? "لا توجد طلبات حالياً" : "No requests right now.";
  return (
    <Desk
      {...{ user, busy, error, index, select }}
      items={
        ar
          ? ["جلسات الإرشاد", "طلبات الساعات الإضافية", "الجلسات المكتملة"]
          : ["Advising sessions", "Credit overloads", "Completed sessions"]
      }
    >
      {offline && (
        <p role="alert">
          {ar ? "تعذر التحديث. نحاول مجددًا." : "Could not refresh. Retrying."}
        </p>
      )}
      {index === 0 && (
        <>
          {active && (
            <article className="stack">
              <div className="row">
                <h2>
                  <bdi>{active.topic}</bdi>
                </h2>
                <button
                  disabled={busy}
                  onClick={() => post("sessions/" + active.id + "/complete")}
                >
                  {t("completeSession")}
                </button>
              </div>
              <strong>
                <bdi>
                  {profile?.name_shared
                    ? profile.full_name
                    : alias(profile?.anonymous_alias)}
                </bdi>
              </strong>
              {record ? (
                <details>
                  <summary>
                    {t("gpa")} <Bidi>{record.gpa}</Bidi> · {t("completedHours")}{" "}
                    {record.completed_hours}
                  </summary>
                  {record.courses.map((c, i) => (
                    <p key={i}>
                      <Bidi>{c.code}</Bidi> <bdi>{c.name}</bdi> ·{" "}
                      <Bidi>{c.grade}</Bidi>
                    </p>
                  ))}
                </details>
              ) : (
                <small>{ar ? "الدرجات غير متاحة" : "Grades unavailable"}</small>
              )}
              <ChatPanel
                key={active.id}
                sessionId={active.id}
                sessionStatus={active.status}
                currentRole="advisor"
              />
            </article>
          )}
          <h2>
            {ar ? "قائمة الانتظار" : "Waiting list"} ({queue.length})
          </h2>
          {!queue.length && <p>{empty}</p>}
          {queue.map((s) => (
            <article className="row" key={s.id}>
              <div>
                <strong>
                  <bdi>{s.topic}</bdi>
                </strong>
                <small>
                  <bdi>
                    {s.student?.name_shared
                      ? s.student.full_name
                      : alias(s.student?.anonymous_alias)}
                  </bdi>
                </small>
              </div>
              <button
                className="primary"
                disabled={busy || !!active}
                onClick={() => post("sessions/" + s.id + "/accept")}
              >
                {t("acceptSession")}
              </button>
            </article>
          ))}
        </>
      )}
      {index === 1 &&
        (!reviews.length ? (
          <p>{empty}</p>
        ) : (
          reviews.map((r) => (
            <article key={r.id} className="stack">
              <h2>
                <bdi>{alias(r.student_alias)}</bdi> · {r.requested_credits}{" "}
                {ar ? "ساعة" : "credits"}
              </h2>
              <p dir="auto">{r.reason}</p>
              {r.status === "pending" ? (
                <div className="actions">
                  {["approved", "rejected"].map((decision, i) => (
                    <button
                      disabled={busy}
                      key={decision}
                      onClick={() =>
                        post("reviews/" + r.id + "/decide", { decision })
                      }
                    >
                      {(ar ? ["موافقة", "رفض"] : ["Approve", "Reject"])[i]}
                    </button>
                  ))}
                </div>
              ) : (
                <strong>
                  {ar
                    ? r.status === "approved"
                      ? "مقبول"
                      : "مرفوض"
                    : r.status}
                </strong>
              )}
            </article>
          ))
        ))}
      {index === 2 &&
        (sessions.some((s) => s.status === "completed") ? (
          sessions
            .filter((s) => s.status === "completed")
            .map((s) => (
              <article key={s.id}>
                <bdi>{s.topic}</bdi>
                <small>
                  <Bidi>{s.completed_at}</Bidi>
                </small>
              </article>
            ))
        ) : (
          <p>{empty}</p>
        ))}
    </Desk>
  );
}
