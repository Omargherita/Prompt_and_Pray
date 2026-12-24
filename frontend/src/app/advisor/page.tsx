"use client";
import { Timestamp } from "@/components/Timestamp";

import React, { useEffect, useState } from "react";

import { Desk } from "@/components/Desk";
import { useWorkspace } from "@/lib/workspace";

import { Bidi } from "@/components/BidiText";
import { ChatPanel } from "@/components/ChatPanel";
import { apiFetch } from "@/lib/api";

import type { ChatSession } from "@/lib/types";

export default function AdvisorPage() {
  const { user, ar, t, busy, error, run } = useWorkspace("advisor");
  const [index, select] = useState(0);
  const [active, setActive] = useState<ChatSession | null>(null);
  const [selectedCompletedId, setSelectedCompletedId] = useState<number | null>(
    null,
  );
  const [sessions, setSessions] = useState<ChatSession[]>([]);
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
        const queue = await apiFetch<{
          active_session: ChatSession | null;
          sessions: ChatSession[];
        }>("/api/advisor/sessions", { signal });
        if (!signal.aborted) {
          setActive(queue.active_session);
          setSessions(queue.sessions);

          setOffline(false);
        }
      } catch {
        if (!signal.aborted) {
          setOffline(true);
          setActive(null);
          setSessions([]);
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
  function post(route: string) {
    run(async () => {
      await apiFetch("/api/advisor/" + route, {
        method: "POST",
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
          ? ["جلسات الإرشاد", "الجلسات المكتملة"]
          : ["Advising sessions", "Completed sessions"]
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
      {index === 1 && (() => {
        const completedSessions = sessions.filter(
          (s) => s.status === "completed",
        );
        const selected =
          completedSessions.find((s) => s.id === selectedCompletedId) ?? null;
        if (!completedSessions.length) return <p>{empty}</p>;
        return (
          <>
            {selected && (
              <article className="stack">
                <div className="row">
                  <h2>
                    <bdi>{selected.topic}</bdi>
                  </h2>
                  <button
                    type="button"
                    className="plain"
                    onClick={() => setSelectedCompletedId(null)}
                  >
                    {ar ? "إغلاق" : "Close"}
                  </button>
                </div>
                <div className="row">
                  <strong>
                    <bdi>
                      {selected.student?.name_shared
                        ? selected.student.full_name
                        : alias(selected.student?.anonymous_alias)}
                    </bdi>
                  </strong>
                  <small>
                    <Timestamp value={selected.completed_at} />
                  </small>
                </div>
                <ChatPanel
                  key={selected.id}
                  sessionId={selected.id}
                  sessionStatus="completed"
                  currentRole="advisor"
                />
              </article>
            )}
            {completedSessions.map((s) => (
              <button
                type="button"
                className="plain row"
                key={s.id}
                aria-pressed={selected?.id === s.id}
                onClick={() =>
                  setSelectedCompletedId((cur) => (cur === s.id ? null : s.id))
                }
              >
                <div>
                  <strong>
                    <bdi>{s.topic}</bdi>
                  </strong>
                  {s.student && (
                    <small>
                      <bdi>
                        {s.student.name_shared
                          ? s.student.full_name
                          : alias(s.student.anonymous_alias)}
                      </bdi>
                    </small>
                  )}
                </div>
                <small>
                  <Timestamp value={s.completed_at} />
                </small>
              </button>
            ))}
          </>
        );
      })()}
    </Desk>
  );
}
