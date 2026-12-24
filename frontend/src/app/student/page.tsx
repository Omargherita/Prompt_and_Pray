"use client";

import { ArrowUp, CircleCheck, Clock3 } from "lucide-react";
import { Timestamp } from "@/components/Timestamp";
import { useI18n } from "@/lib/i18n";
import React, { useEffect, useRef, useState } from "react";

import { Desk } from "@/components/Desk";
import { useWorkspace } from "@/lib/workspace";
import { datasetLabel } from "@/lib/datasetLabel";

import { Bidi } from "@/components/BidiText";

import { WeeklyTimetable } from "@/components/WeeklyTimetable";
import { ChatPanel } from "@/components/ChatPanel";
import { ConfirmModal } from "@/components/ConfirmModal";
import { apiFetch, errorText } from "@/lib/api";

import type {
  BuildScheduleResponse,
  ChatSession,
  Dataset,
  EligibilityCourse,
  PlanCourse,
  StudyPlan,
} from "@/lib/types";

type Tab = "plan" | "eligible" | "schedule" | "whatif" | "advisor";

interface ScheduleTurn {
  id: string;
  role: "user" | "assistant";
  text: string;
  result?: BuildScheduleResponse;
  selectedRank?: number;
  elapsedMs?: number;
}

export default function StudentPage() {
  const { user, ar, lang, t, busy, error, run, setError } =
    useWorkspace("student");
  const [tab, setTab] = useState<Tab>("plan");

  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [plans, setPlans] = useState<StudyPlan[]>([]);
  const [pendingPlan, setPendingPlan] = useState<StudyPlan | null>(null);
  const [editRows, setEditRows] = useState<PlanCourse[]>([]);
  const [uploadStatus, setUploadStatus] = useState<string>("");
  const [uploadErr, setUploadErr] = useState<unknown>(null);
  const [uploading, setUploading] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<{
    id: number;
    name: string;
  } | null>(null);

  const [eligible, setEligible] = useState<EligibilityCourse[]>([]);
  const [eligFilter, setEligFilter] = useState<string>("all");

  const [prompt, setPrompt] = useState("");
  const confirmedPlan = plans.find((p) => p.status === "confirmed") || null;
  const scheduleLocked = uploading || Boolean(pendingPlan) || !confirmedPlan;
  const dataset = datasets.find((d) => d.id === confirmedPlan?.dataset_id);
  const activeDataset =
    datasets.find((d) => d.id === user?.active_dataset_id) ??
    datasets.find((d) => Boolean(d.is_default)) ??
    dataset;
  const summer = activeDataset?.semester_type === "summer";
  const scheduleChips = (
    summer
      ? [
          {
            label: ar ? "6 ساعات" : "6 credits",
            text: ar ? "بدي أسجل 6 ساعات هالفصل" : "I want 6 credit hours",
          },
          {
            label: ar ? "9 ساعات" : "9 credits",
            text: ar ? "بدي أسجل 9 ساعات هالفصل" : "I want 9 credit hours",
          },
        ]
      : [
          {
            label: ar ? "12 ساعة (فصل خفيف)" : "12 credits (lighter)",
            text: ar ? "بدي أسجل 12 ساعة (فصل خفيف)" : "I want 12 credit hours (lighter semester)",
          },
          {
            label: ar ? "15 ساعة" : "15 credits",
            text: ar ? "بدي أسجل 15 ساعة هالفصل" : "I want 15 credit hours",
          },
          {
            label: ar ? "18 ساعة" : "18 credits",
            text: ar ? "بدي أسجل 18 ساعة هالفصل" : "I want 18 credit hours",
          },
        ]
  ).concat([
    {
      label: ar ? "بدون محاضرات الثامنة" : "Avoid 8 AM",
      text: ar ? "وما بدي محاضرات الساعة 8" : "no 8 AM lectures",
    },
    {
      label: ar ? "أفضل الخميس فارغًا" : "Prefer Thursdays off",
      text: ar ? "والخميس فاضي إذا بتقدر" : "Thursday free if possible",
    },
    {
      label: ar ? "أقل عدد أيام دوام" : "Fewest campus days",
      text: ar ? "بأقل عدد أيام دوام ممكن في الجامعة" : "fewest campus days possible",
    },
  ]);
  const appendPromptChip = (snippet: string) => {
    if (scheduleLocked || schedLoading) return;
    setPrompt((prev) => {
      const trimmed = prev.trim();
      if (!trimmed) return snippet;
      if (trimmed.includes(snippet)) return trimmed;
      return `${trimmed}${ar ? "، " : ", "}${snippet}`;
    });
  };

  const [liveVerify, setLiveVerify] = useState<
    StudyPlan["gpa_verification"] | null
  >(null);
  const [schedTurns, setSchedTurns] = useState<ScheduleTurn[]>([]);
  const [activeResultTurnId, setActiveResultTurnId] = useState<string | null>(
    null,
  );
  const [schedLoading, setSchedLoading] = useState(false);
  const [schedErr, setSchedErr] = useState("");
  const schedFeedRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (schedFeedRef.current) {
      schedFeedRef.current.scrollTop = schedFeedRef.current.scrollHeight;
    }
  }, [schedTurns.length, schedLoading]);

  const [whatIfCodes, setWhatIfCodes] = useState("");
  const [whatIfRes, setWhatIfRes] = useState<
    | {
        code: string;
        name: string;
        before_status: string;
        after_status: string;
        reasons_en: string[];
        reasons_ar: string[];
      }[]
    | null
  >(null);

  // Advisor chat + consent (OFF by default!) + rating
  const [chatSessions, setChatSessions] = useState<ChatSession[] | null>(null);
  const [shareName, setShareName] = useState(false);
  const [shareGrades, setShareGrades] = useState(false);
  const [topic, setTopic] = useState("");
  const [ratingDraft, setRatingDraft] = useState<{
    id: number;
    value: number;
    text: string;
  } | null>(null);
  const [ratedId, setRatedId] = useState<number | null>(null);
  const [advisorSubTab, setAdvisorSubTab] = useState<"current" | "archive">(
    "current",
  );
  const [selectedArchiveId, setSelectedArchiveId] = useState<number | null>(
    null,
  );
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState("");
  const [syncFailed, setSyncFailed] = useState(false);

  // ChatPanel handles messages. Refresh session status independently of message traffic.
  useEffect(() => {
    if (tab !== "advisor" || chatBusy || !user) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;
    async function sync() {
      try {
        const data = await apiFetch<{ sessions: ChatSession[] }>(
          "/api/chat/my-sessions",
          { signal },
        );
        if (!signal.aborted) {
          setChatSessions(data.sessions);
          setSyncFailed(false);
        }
      } catch {
        if (!signal.aborted) setSyncFailed(true);
      } finally {
        if (!signal.aborted) timer = window.setTimeout(sync, 4000);
      }
    }
    sync();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [tab, chatBusy, user]);

  const refreshAll = async () => {
    const [dsRes, pRes] = await Promise.all([
      apiFetch<{ datasets: Dataset[] }>("/api/student/datasets"),
      apiFetch<{ plans: StudyPlan[] }>("/api/student/plans"),
    ]);
    setDatasets(dsRes.datasets);
    setLiveVerify(null);
    setPlans(pRes.plans);
    setSchedTurns([]);
    setActiveResultTurnId(null);
    setWhatIfRes(null);
    const pending =
      pRes.plans.find((p) => p.status === "pending_confirmation") ?? null;
    setPendingPlan(pending);
    setEditRows(
      pending?.courses.map((c) => ({
        ...c,
        include_in_kb: c.include_in_kb ?? true,
      })) ?? [],
    );

    const active = pRes.plans.find((p) => p.status === "confirmed");
    if (active) {
      await Promise.all([
        apiFetch<NonNullable<StudyPlan["gpa_verification"]>>(
          `/api/student/plans/${active.id}/verify-gpa?scale=jordan_4_0`,
        ).then(setLiveVerify),
        apiFetch<{ courses: EligibilityCourse[] }>(
          "/api/student/what-can-i-take",
        ).then(({ courses }) => setEligible(courses)),
      ]);
    } else {
      setEligible([]);
    }
  };

  useEffect(() => {
    if (user) run(refreshAll);
  }, [user]);
  const handlePlanUpload = async (file: File) => {
    setUploadErr(null);
    setUploadStatus("");
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch<{ plan: StudyPlan }>(
        "/api/student/plans/upload",
        {
          method: "POST",
          body: fd,
        },
      );
      setPendingPlan(res.plan);
      setEditRows(res.plan.courses.map((c) => ({ ...c, include_in_kb: true })));
      setUploadStatus(
        lang === "ar"
          ? "تم فحص الملف وحجب الترويسة محلياً. يرجى مراجعة المواد وتأكيدها."
          : "Header hidden. Review the courses below and confirm your plan.",
      );
      setTab("plan");
    } catch (err) {
      setUploadErr(err);
    } finally {
      setUploading(false);
    }
  };

  const handleConfirmPending = async () => {
    if (!pendingPlan) return;
    await apiFetch(`/api/student/plans/${pendingPlan.id}/confirm`, {
      method: "POST",
      body: JSON.stringify({ courses: editRows }),
    });
    setPendingPlan(null);
    setUploadStatus(
      lang === "ar" ? "تم تأكيد الخطة وحفظها." : "Plan confirmed and saved.",
    );
    await refreshAll();
  };

  const handleDeletePlan = async (planId: number) => {
    await apiFetch(`/api/student/plans/${planId}`, { method: "DELETE" });
    if (pendingPlan?.id === planId) setPendingPlan(null);
    await refreshAll();
  };

  const runBuildSchedule = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (scheduleLocked) {
      setSchedErr(
        uploading
          ? ar
            ? "جاري معالجة الخطة الدراسية..."
            : "Processing your study plan..."
          : pendingPlan
            ? ar
              ? "يرجى مراجعة وتأكيد الخطة الدراسية أولًا قبل استخدام مساعد الجدول."
              : "Please review and confirm your study plan before using the schedule builder."
            : ar
              ? "ارفع خطتك وأكّد المواد أولًا."
              : "Upload and confirm a study plan first.",
      );
      return;
    }
    const message = prompt.trim();
    if (!message || schedLoading) return;
    setSchedErr("");
    setSchedLoading(true);
    const history = schedTurns.map(({ role, text }) => ({ role, text }));
    const userTurnId = `u-${Date.now()}`;
    setSchedTurns((prev) => [
      ...prev,
      { id: userTurnId, role: "user", text: message },
    ]);
    setPrompt("");
    const startedAt = performance.now();
    try {
      const res = await apiFetch<BuildScheduleResponse>(
        "/api/student/build-schedule",
        {
          method: "POST",
          body: JSON.stringify({ prompt: message, lang, history }),
        },
      );
      const elapsedMs = Math.max(1, Math.round(performance.now() - startedAt));
      const replyText =
        (ar
          ? res.assistant_reply_ar || res.explanations?.ar
          : res.assistant_reply_en || res.explanations?.en) ||
        (res.schedules.length
          ? ar
            ? `اقترحت لك ${res.schedules.length} خيارات للجدول.`
            : `I found ${res.schedules.length} schedule options for you.`
          : ar
            ? "لم أجد جدولًا مطابقًا لكل الشروط. جرّب تخفيف شرط أو تعديل الساعات."
            : "No schedule matched all conditions. Try relaxing a constraint or adjusting credits.");
      const assistantTurnId = `a-${res.id}-${Date.now()}`;
      setSchedTurns((prev) => [
        ...prev,
        {
          id: assistantTurnId,
          role: "assistant",
          text: replyText,
          result: res,
          selectedRank: 0,
          elapsedMs,
        },
      ]);
      setActiveResultTurnId(assistantTurnId);
    } catch (err) {
      setSchedErr(errorText(err, lang));
    } finally {
      setSchedLoading(false);
    }
  };

  const runWhatIf = async (e: React.FormEvent) => {
    e.preventDefault();
    const codes = whatIfCodes.split(/[\s,;]+/).filter(Boolean);
    if (!codes.length) return;
    const res = await apiFetch<{
      newly_blocked_or_changed: NonNullable<typeof whatIfRes>;
    }>("/api/student/what-if", {
      method: "POST",
      body: JSON.stringify({ postpone_or_fail_codes: codes }),
    });
    setWhatIfRes(res.newly_blocked_or_changed);
  };

  const saveChat = async (action: () => Promise<void>) => {
    setChatBusy(true);
    setChatError("");
    try {
      await action();
    } catch (error) {
      setChatError(errorText(error, lang));
    } finally {
      setChatBusy(false);
    }
  };

  const startAdvisorChat = () =>
    saveChat(async () => {
      const { session } = await apiFetch<{ session: ChatSession }>(
        "/api/chat/sessions",
        {
          method: "POST",
          body: JSON.stringify({
            topic:
              topic ||
              (lang === "ar" ? "مراجعة الجدول الدراسي" : "Schedule Review"),
            share_name_consent: shareName,
            share_grades_consent: shareGrades,
          }),
        },
      );
      setChatSessions((prev) => [
        session,
        ...(prev ?? []).filter((s) => s.id !== session.id),
      ]);
      setShareName(false);
      setShareGrades(false);
      setTopic("");
    });

  const toggleLiveConsent = (
    sessId: number,
    nextName: boolean,
    nextGrades: boolean,
  ) =>
    saveChat(async () => {
      await apiFetch(`/api/chat/sessions/${sessId}/consent`, {
        method: "PATCH",
        body: JSON.stringify({
          share_name_consent: nextName,
          share_grades_consent: nextGrades,
        }),
      });
      setChatSessions(
        (prev) =>
          prev &&
          prev.map((s) =>
            s.id === sessId
              ? {
                  ...s,
                  share_name_consent: nextName,
                  share_grades_consent: nextGrades,
                }
              : s,
          ),
      );
    });

  const [search, setSearch] = useState("");
  if (!user) return <p role="status">{error || "…"}</p>;

  const st = confirmedPlan?.standing_detail;

  const pendingDataset = datasets.find((d) => d.id === pendingPlan?.dataset_id);
  const activeChat = chatSessions?.find(
    (s) => s.status === "waiting" || s.status === "active",
  );
  const completedSessions = (chatSessions ?? []).filter(
    (s) => s.status === "completed",
  );
  const unratedCompleted = completedSessions.find((s) => !s.my_rating);
  const selectedArchive =
    completedSessions.find((s) => s.id === selectedArchiveId) ?? null;

  const rating =
    ratingDraft && ratingDraft.id === unratedCompleted?.id
      ? ratingDraft
      : {
          id: unratedCompleted?.id ?? 0,
          value: unratedCompleted?.my_rating ?? 0,
          text: unratedCompleted?.my_rating_description ?? "",
        };
  const submitRating = () =>
    saveChat(async () => {
      const submittedId = rating.id;
      const submittedValue = rating.value;
      const submittedText = rating.text;
      await apiFetch("/api/student/ratings", {
        method: "POST",
        body: JSON.stringify({
          session_id: submittedId,
          rating: submittedValue,
          description: submittedText,
        }),
      });
      setChatSessions((prev) =>
        prev
          ? prev.map((s) =>
              s.id === submittedId
                ? {
                    ...s,
                    my_rating: submittedValue,
                    my_rating_description: submittedText,
                  }
                : s,
            )
          : prev,
      );
      setRatingDraft(null);
      setRatedId(submittedId);
      setSelectedArchiveId(submittedId);
      setAdvisorSubTab("archive");
    });

  const tabs: Tab[] = ["plan", "eligible", "schedule", "whatif", "advisor"];
  const labels = [
    t("tabPlan"),
    t("tabEligible"),
    t("tabSchedule"),

    t("tabWhatIf"),
    t("tabAdvisor"),
  ];
  const v = liveVerify,
    cmp = v?.comparison;
  const filtered = eligible.filter(
    (c) =>
      (eligFilter === "all" || c.status === eligFilter) &&
      (c.code + " " + c.name)
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const deleteButton = (id: number, name: string) => (
    <button
      type="button"
      disabled={busy}
      onClick={() => setDeleteTarget({ id, name })}
    >
      {t("deletePlan")}
    </button>
  );
  const consent = (
    name: boolean,
    grades: boolean,
    change: (name: boolean, grades: boolean) => void,
  ) => (
    <div className="actions">
      <label>
        <input
          disabled={chatBusy}
          type="checkbox"
          checked={name}
          onChange={(e) => change(e.target.checked, grades)}
        />
        {t("shareName")}
      </label>
      <label>
        <input
          disabled={chatBusy}
          type="checkbox"
          checked={grades}
          onChange={(e) => change(name, e.target.checked)}
        />
        {t("shareGrades")}
      </label>
    </div>
  );
  const needsPlan = !confirmedPlan && ["eligible", "whatif"].includes(tab);
  return (
    <Desk
      user={user}
      busy={busy || uploading || schedLoading}
      error={error}
      items={labels}
      index={tabs.indexOf(tab)}
      select={(i) => {
        setError(null);
        setTab(tabs[i]);
      }}
    >
      {st && (() => {
        const finishedNoRemedial =
          st.completed_hours_without_remedial ?? st.passed_plan_hours;
        const totalPlanHours = confirmedPlan?.plan_total_hours ?? 0;
        const completedDisplay =
          totalPlanHours > 0
            ? `${finishedNoRemedial}/${totalPlanHours}`
            : `${finishedNoRemedial}`;
        return (
          <div className="metrics">
            {[
              cmp?.computed_gpa.toFixed(2) ?? "—",
              completedDisplay,
              st.in_progress_hours,
            ].map((n, i) => (
              <div key={i}>
                <div>
                  <small>
                    {
                      [
                        t("gpa"),
                        t("completedHours"),
                        t("inProgressHours"),
                      ][i]
                    }
                  </small>
                  <strong>
                    <Bidi>{n}</Bidi>
                  </strong>
                </div>
                {i === 0 ? (
                  <svg
                    className="gpa-ring"
                    viewBox="0 0 40 40"
                    aria-hidden="true"
                  >
                    <circle cx="20" cy="20" r="17" />
                    <circle
                      cx="20"
                      cy="20"
                      r="17"
                      pathLength="100"
                      strokeDasharray={`${(cmp?.computed_gpa ?? 0) * 25} 100`}
                    />
                  </svg>
                ) : i === 1 ? (
                  <CircleCheck />
                ) : (
                  <Clock3 />
                )}
              </div>
            ))}
          </div>
        );
      })()}
      {needsPlan && (
        <article className="stack">
          <p>
            {ar
              ? "ارفع خطتك وأكّد المواد أولًا."
              : "Upload and confirm a study plan first."}
          </p>
          <button onClick={() => setTab("plan")}>{t("tabPlan")}</button>
        </article>
      )}
      {tab === "plan" && (
        <>
          {!pendingPlan && (
            <article className="stack upload-card">
              <h2>{t("uploadPlan")}</h2>
              <label>
                <Bidi>PDF · PNG · JPG</Bidi>
                <input
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png"
                  disabled={uploading || busy}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handlePlanUpload(f);
                    e.target.value = "";
                  }}
                />
              </label>
            </article>
          )}
          {uploadErr != null && (
            <p role="alert" dir="auto">
              {errorText(uploadErr, lang)}
            </p>
          )}
          {uploadStatus && <p role="status">{uploadStatus}</p>}
          {pendingPlan && (
            <article className="stack">
              <h2>
                <bdi>{pendingPlan.original_filename}</bdi>
              </h2>
              {pendingDataset && (
                <small>{datasetLabel(pendingDataset, lang)}</small>
              )}
              {pendingPlan.header_redacted_image && (
                <details>
                  <summary>
                    {ar ? "معاينة النسخة المحجوبة" : "Masked preview"}
                  </summary>
                  <img
                    src={
                      "/api/student/plans/" +
                      pendingPlan.id +
                      "/redacted-preview"
                    }
                    alt={ar ? "معاينة الخطة" : "Plan preview"}
                  />
                </details>
              )}
              {planNotices(pendingPlan, ar).map((m, i) => (
                <p className="warning" key={i} dir="auto">
                  {m}
                </p>
              ))}
              {(ar
                ? pendingPlan.questions_ar?.length
                  ? pendingPlan.questions_ar
                  : pendingPlan.questions
                : pendingPlan.questions
              ).map((question, i) => (
                <p className="ocr-question" key={`question-${i}`} dir="auto">
                  <strong>{ar ? "يرجى التصحيح: " : "Please correct: "}</strong>
                  {question}
                </p>
              ))}
              <PlanRows rows={editRows} update={setEditRows} />
              <button
                onClick={() =>
                  setEditRows([
                    ...editRows,
                    {
                      raw_code: "",
                      catalog_code: "",
                      equivalent_code: "",
                      name: "",
                      credits: 0,
                      grade: "",
                      status: "unknown",
                      term: "",
                      bucket: "",
                      include_in_kb: true,
                    },
                  ])
                }
              >
                {ar ? "إضافة مادة" : "Add course"}
              </button>
              <div className="actions">
                <button
                  className="primary"
                  disabled={
                    busy ||
                    !editRows.some((r) => r.include_in_kb) ||
                    editRows.some(
                      (r) =>
                        r.include_in_kb &&
                        !(r.catalog_code || r.raw_code).trim(),
                    )
                  }
                  onClick={() => run(handleConfirmPending)}
                >
                  {t("confirmPlan")}
                </button>
                {deleteButton(pendingPlan.id, pendingPlan.original_filename)}
              </div>
            </article>
          )}
          {confirmedPlan && (
            <article className="stack record-card">
              <div className="row">
                <h2>
                  <bdi>{confirmedPlan.original_filename}</bdi>
                </h2>
                {deleteButton(confirmedPlan.id, confirmedPlan.original_filename)}
              </div>
              <small>
                {dataset && datasetLabel(dataset, lang)} ·{" "}
                {ar ? st?.classification_ar : st?.classification_en}
              </small>
              <details>
                <summary>
                  {ar ? "المواد المؤكدة" : "Confirmed courses"} (
                  {confirmedPlan.courses.length})
                </summary>
                {confirmedPlan.courses.map((c, i) => (
                  <p key={i}>
                    <Bidi>{c.catalog_code || c.raw_code}</Bidi>{" "}
                    <bdi>{c.name}</bdi> · <bdi>{gradeLabel(c, ar)}</bdi>
                  </p>
                ))}
              </details>
              <h2>
                {ar ? "التحقق من المعدل والساعات" : "Verify GPA and credits"}
              </h2>
              <details>
                <summary>
                  {ar
                    ? "سلم الجامعة الهاشمية من ٤ نقاط بفواصل ربع نقطة"
                    : "HU grading scale · 4.0 in quarter steps"}
                </summary>
                <p>
                  <Bidi>
                    A+ 4.00 · A 3.75 · A− 3.50 · B+ 3.25 · B 3.00 · B− 2.75 · C+
                    2.50 · C 2.25 · C− 2.00 · D+ 1.75 · D 1.50 · F 0.00
                  </Bidi>
                </p>
              </details>
              {v && cmp && (
                <>
                  <p
                    className={
                      v.gpa_mismatch || v.hours_mismatch ? "warning" : ""
                    }
                  >
                    {ar ? v.summary_ar : v.summary_en}
                  </p>
                  <table>
                    <thead>
                      <tr>
                        {(ar
                          ? ["البيان", "المطبوع", "المحسوب", "الفرق"]
                          : ["Measure", "Printed", "Calculated", "Difference"]
                        ).map((h) => (
                          <th key={h}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {[
                        [
                          t("gpa"),
                          cmp.printed_gpa,
                          cmp.computed_gpa.toFixed(2),
                          cmp.gpa_delta,
                        ],
                        [
                          t("completedHours"),
                          cmp.printed_hours,
                          cmp.computed_hours_with_exempt,
                          cmp.hours_delta,
                        ],
                      ].map((r, i) => (
                        <tr key={i}>
                          {r.map((x, j) => (
                            <td key={j}>
                              <bdi>{x ?? "—"}</bdi>
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <details>
                    <summary>
                      {ar ? "المواد المستثناة" : "Exclusions"} (
                      {v.excluded_breakdown.length})
                    </summary>
                    {v.excluded_breakdown.map((x, i) => (
                      <p key={i}>
                        <Bidi>{x.code}</Bidi> {ar ? x.reason_ar : x.reason_en}
                      </p>
                    ))}
                  </details>
                </>
              )}
            </article>
          )}
          {plans
            .filter(
              (p) => p.id !== confirmedPlan?.id && p.id !== pendingPlan?.id,
            )
            .map((p) => (
              <article className="row" key={p.id}>
                <bdi>{p.original_filename}</bdi>
                {deleteButton(p.id, p.original_filename)}
              </article>
            ))}
        </>
      )}
      {tab === "eligible" && !needsPlan && (
        <>
          <div className="actions">
            <input
              type="search"
              placeholder={
                ar ? "ابحث بالرمز أو الاسم" : "Search by code or name"
              }
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <select
              aria-label={ar ? "الحالة" : "Status"}
              value={eligFilter}
              onChange={(e) => setEligFilter(e.target.value)}
            >
              <option value="all">{ar ? "كل الحالات" : "All statuses"}</option>
              {(
                [
                  "allowed",
                  "conditional",
                  "blocked",
                  "completed",
                  "in_progress",
                  "repeatable",
                ] as const
              ).map((k) => (
                <option value={k} key={k}>
                  {t(k)}
                </option>
              ))}
            </select>
          </div>
          {filtered.length === 0 && (
            <p>{ar ? "لا توجد مواد مطابقة" : "No matching courses"}</p>
          )}
          {filtered.map((c) => (
            <article className="course-card" key={c.code}>
              <details>
                <summary>
                  <Bidi>{c.code}</Bidi> <bdi>{c.name}</bdi> · {c.credits}{" "}
                  {ar ? "ساعة" : "credits"} <em>{t(c.status)}</em>
                </summary>
                <p>{(ar ? c.reasons_ar : c.reasons_en).join(" ")}</p>
                {c.sections.map((s, i) => (
                  <small key={i}>
                    <Bidi>#{s.section}</Bidi> ·{" "}
                    {ar
                      ? s.days
                          .split("|")
                          .map(
                            (day) =>
                              (
                                ({
                                  Sun: "الأحد",
                                  Mon: "الإثنين",
                                  Tue: "الثلاثاء",
                                  Wed: "الأربعاء",
                                  Thu: "الخميس",
                                  Fri: "الجمعة",
                                  Sat: "السبت",
                                }) as Record<string, string>
                              )[day] ?? day,
                          )
                          .join("، ")
                      : s.days}{" "}
                    <Bidi>
                      {s.start_time}–{s.end_time}
                    </Bidi>{" "}
                    <bdi>
                      {s.room} · {s.instructor}
                    </bdi>
                  </small>
                ))}
              </details>
            </article>
          ))}
        </>
      )}
      {tab === "schedule" && (() => {
        const resultTurns = schedTurns.filter((turn) => Boolean(turn.result));
        const activeResultTurn =
          resultTurns.find((turn) => turn.id === activeResultTurnId) ??
          resultTurns[resultTurns.length - 1] ??
          null;
        const activeRes = activeResultTurn?.result;
        const activeRankIdx = activeResultTurn?.selectedRank ?? 0;
        const activeChoice = activeRes?.schedules[activeRankIdx];
        return (
          <>
            <article className="stack schedule-chat">
              <div className="row">
                <div>
                  <h2>{t("tabSchedule")}</h2>
                  {activeDataset && (
                    <small>
                      {ar ? "الفصل النشط:" : "Active semester:"}{" "}
                      {datasetLabel(activeDataset, lang)}
                      {activeDataset.term && (
                        <>
                          {" · "}
                          <Bidi>{activeDataset.term}</Bidi>
                        </>
                      )}
                    </small>
                  )}
                </div>
                {schedTurns.length > 0 && (
                  <button
                    type="button"
                    className="plain"
                    disabled={schedLoading}
                    onClick={() => {
                      setSchedTurns([]);
                      setActiveResultTurnId(null);
                      setSchedErr("");
                    }}
                  >
                    {ar ? "محادثة جديدة" : "New chat"}
                  </button>
                )}
              </div>
              {scheduleLocked && (
                <div className="stack">
                  <p role="status">
                    {uploading
                      ? ar
                        ? "جاري معالجة الخطة الدراسية..."
                        : "Processing your study plan..."
                      : pendingPlan
                        ? ar
                          ? "خُطتك الدراسية بانتظار المراجعة والتأكيد قبل طلب الجدول."
                          : "Your study plan is awaiting review and confirmation before requesting a schedule."
                        : ar
                          ? "ارفع خطتك الدراسية وأكّد المواد أولًا قبل طلب الجدول."
                          : "Upload and confirm your study plan first before requesting a schedule."}
                  </p>
                  <div className="actions">
                    <button
                      type="button"
                      className="primary"
                      onClick={() => setTab("plan")}
                    >
                      {t("tabPlan")}
                    </button>
                  </div>
                </div>
              )}
              <div
                ref={schedFeedRef}
                className="feed schedule-feed"
                role="log"
                aria-live="polite"
              >
                {!schedTurns.length && (
                  <p>
                    {ar
                      ? "أخبرني كيف تريد جدولك هذا الفصل (عدد الساعات، الأيام الفارغة، أو أوقات المحاضرات) وسأساعدك خطوة بخطوة."
                      : "Tell me how you want your schedule this semester (credits, off days, or preferred times) and we can refine it together."}
                  </p>
                )}
                {schedTurns.map((turn) => {
                  const res = turn.result;
                  return (
                    <div
                      key={turn.id}
                      className={
                        turn.role === "user"
                          ? "bubble mine"
                          : "bubble schedule-reply"
                      }
                    >
                      <small>
                        {turn.role === "user"
                          ? t("roleStudent")
                          : ar
                            ? "المرشد الذكي"
                            : "AI Advisor"}
                        {turn.role === "assistant" && res?.ai_provider_used && (
                          <>
                            {" · "}
                            <Bidi>{res.ai_provider_used}</Bidi>
                          </>
                        )}
                        {turn.role === "assistant" &&
                          res?.used_configured_ai != null && (
                            <>
                              {" · "}
                              {res.used_configured_ai
                                ? ar
                                  ? "رد ذكاء اصطناعي مرتبط بالخطة"
                                  : "Plan-grounded AI"
                                : ar
                                  ? "محرك القواعد الحتمي"
                                  : "Deterministic rules engine"}
                            </>
                          )}
                        {turn.role === "assistant" && turn.elapsedMs != null && (
                          <>
                            {" · "}
                            <Bidi>
                              {turn.elapsedMs >= 1000
                                ? `${(turn.elapsedMs / 1000).toFixed(1)}s`
                                : `${turn.elapsedMs}ms`}
                            </Bidi>
                          </>
                        )}
                      </small>
                      <p dir="auto">{turn.text}</p>
                      {turn.role === "assistant" &&
                        res &&
                        resultTurns.length > 1 && (
                          <div className="actions">
                            <button
                              type="button"
                              aria-pressed={activeResultTurn?.id === turn.id}
                              onClick={() => setActiveResultTurnId(turn.id)}
                            >
                              {ar
                                ? `عرض نتائج هذا الرد (${res.schedules.length})`
                                : `View results below (${res.schedules.length})`}
                            </button>
                          </div>
                        )}
                    </div>
                  );
                })}
                {schedLoading && (
                  <div className="bubble">
                    <small role="status">
                      {ar
                        ? "جارٍ بناء الجدول والتفكير…"
                        : "Building your schedule…"}
                    </small>
                  </div>
                )}
              </div>
              {schedErr && (
                <p role="alert" dir="auto">
                  {schedErr}
                </p>
              )}
              <form
                className="stack schedule-composer"
                onSubmit={runBuildSchedule}
              >
                <div className="actions">
                  <textarea
                    rows={2}
                    required
                    disabled={schedLoading || scheduleLocked}
                    aria-label={ar ? "طلب الجدول" : "Schedule request"}
                    value={prompt}
                    onChange={(e) => setPrompt(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        runBuildSchedule();
                      }
                    }}
                    placeholder={
                      uploading
                        ? ar
                          ? "جاري معالجة الخطة الدراسية..."
                          : "Processing your study plan..."
                        : scheduleLocked
                          ? ar
                            ? "أكّد خطتك الدراسية أولًا لتفعيل المحادثة."
                            : "Confirm your study plan first to enable chat."
                          : schedTurns.length
                            ? ar
                              ? "اطلب تعديلاً (مثلاً: خفف الساعات أو غير يوم الإجازة)..."
                              : "Ask for a change (e.g., fewer credits or a different day off)..."
                            : ar
                              ? "اكتب تفضيلاتك للجدول أو اختر من الاقتراحات بالأسفل..."
                              : "Describe your schedule preferences, or tap a suggestion below..."
                    }
                    dir="auto"
                  />
                  <button
                    className="primary"
                    aria-label={t("buildScheduleBtn")}
                    disabled={schedLoading || scheduleLocked || !prompt.trim()}
                  >
                    <ArrowUp aria-hidden="true" />
                  </button>
                </div>
                <div
                  className="actions"
                  role="group"
                  aria-label={ar ? "اقتراحات سريعة" : "Quick suggestions"}
                >
                  {scheduleChips.map((chip) => (
                    <button
                      key={chip.label}
                      type="button"
                      disabled={schedLoading || scheduleLocked}
                      onClick={() => appendPromptChip(chip.text)}
                    >
                      + {chip.label}
                    </button>
                  ))}
                </div>
              </form>
            </article>
            {activeResultTurn && activeRes && (
              <article className="stack schedule-results">
                <div className="row">
                  <h2>{ar ? "الجداول المقترحة" : "Suggested schedules"}</h2>
                  <small>
                    {ar
                      ? `${activeRes.schedules.length} خيارات`
                      : `${activeRes.schedules.length} options`}
                    {activeResultTurn.elapsedMs != null && (
                      <>
                        {" · "}
                        <Bidi>
                          {activeResultTurn.elapsedMs >= 1000
                            ? `${(activeResultTurn.elapsedMs / 1000).toFixed(1)}s`
                            : `${activeResultTurn.elapsedMs}ms`}
                        </Bidi>
                      </>
                    )}
                  </small>
                </div>
                {activeRes.intent.understood_items.length > 0 && (
                  <details open>
                    <summary>
                      {t("understoodTitle")} (
                      {activeRes.intent.understood_items.length})
                    </summary>
                    {activeRes.intent.understood_items.map((x, i) => (
                      <p key={i}>
                        <em>{t(x.kind)}</em> {ar ? x.text_ar : x.text_en}
                      </p>
                    ))}
                  </details>
                )}
                {activeRes.intent.injection_flags.length > 0 && (
                  <p className="warning">
                    {ar
                      ? activeRes.intent.injection_notice_ar
                      : activeRes.intent.injection_notice_en}
                  </p>
                )}
                {activeRes.schedules.length > 0 ? (
                  <>
                    <div className="actions">
                      {activeRes.schedules.map((s, i) => (
                        <button
                          key={s.rank}
                          type="button"
                          aria-pressed={i === activeRankIdx}
                          onClick={() =>
                            setSchedTurns((prev) =>
                              prev.map((item) =>
                                item.id === activeResultTurn.id
                                  ? { ...item, selectedRank: i }
                                  : item,
                              ),
                            )
                          }
                        >
                          {ar ? "جدول" : "Option"} {s.rank} · {s.total_credits}{" "}
                          {ar ? "ساعة" : "cr"}
                          {s.campus_days_count != null && (
                            <>
                              {" · "}
                              {s.campus_days_count} {ar ? "أيام" : "days"}
                            </>
                          )}
                        </button>
                      ))}
                    </div>
                    {activeChoice && (
                      <WeeklyTimetable
                        key={`${activeResultTurn.id}-${activeRankIdx}`}
                        sections={activeChoice.sections}
                      />
                    )}
                  </>
                ) : (
                  <p>
                    {ar
                      ? "لا يوجد جدول مطابق لكل الشروط. جرّب تخفيف شرط أو تعديل الساعات من المحادثة أعلاه."
                      : "No matching schedule. Try relaxing a constraint or adjusting credits in the chat above."}
                  </p>
                )}
              </article>
            )}
          </>
        );
      })()}
      {tab === "whatif" && !needsPlan && (
        <article className="stack">
          <form className="stack" onSubmit={(e) => run(() => runWhatIf(e))}>
            <label>
              {ar
                ? "رموز المواد التي قد تؤجلها أو ترسب فيها، مفصولة بمسافات"
                : "Enter course codes you might postpone or fail, separated by spaces"}
              <input
                dir="ltr"
                required
                value={whatIfCodes}
                onChange={(e) => setWhatIfCodes(e.target.value)}
              />
            </label>
            <button className="primary" disabled={busy}>
              {ar ? "عرض الأثر" : "Check impact"}
            </button>
          </form>
          {whatIfRes?.length === 0 && (
            <p>{ar ? "لم تتغير أهلية المواد" : "No changes to eligibility"}</p>
          )}
          {whatIfRes?.map((c) => (
            <div key={c.code}>
              <strong>
                <Bidi>{c.code}</Bidi> <bdi>{c.name}</bdi>
              </strong>
              <p>
                {t(c.before_status as EligibilityCourse["status"])}{" "}
                {ar ? "←" : "→"}{" "}
                {t(c.after_status as EligibilityCourse["status"])}
              </p>
              <small>{(ar ? c.reasons_ar : c.reasons_en).join(" ")}</small>
            </div>
          ))}
        </article>
      )}
      {tab === "advisor" && (
        <>
          <div
            className="segments"
            role="tablist"
            aria-label={ar ? "أقسام الإرشاد" : "Advising views"}
          >
            <button
              type="button"
              role="tab"
              aria-selected={advisorSubTab === "current"}
              aria-pressed={advisorSubTab === "current"}
              onClick={() => setAdvisorSubTab("current")}
            >
              {ar ? "الجلسة الحالية" : "Current session"}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={advisorSubTab === "archive"}
              aria-pressed={advisorSubTab === "archive"}
              onClick={() => setAdvisorSubTab("archive")}
            >
              {ar ? "أرشيف الجلسات" : "Past sessions"} (
              {completedSessions.length})
            </button>
          </div>
          {(syncFailed || chatError) && (
            <p role="alert">
              {chatError ||
                (ar
                  ? "تعذر التحديث. نحاول مجددًا."
                  : "Unable to refresh. Retrying.")}
            </p>
          )}
          {advisorSubTab === "current" && (
            <>
              {activeChat ? (
                <article className="stack">
                  <h2>
                    <bdi>{activeChat.topic}</bdi>
                  </h2>
                  <small>
                    {activeChat.status === "waiting"
                      ? ar
                        ? "بانتظار المرشد"
                        : "Waiting for advisor"
                      : ar
                        ? "جلسة نشطة"
                        : "In session"}
                  </small>
                  {consent(
                    !!activeChat.share_name_consent,
                    !!activeChat.share_grades_consent,
                    (a, b) => toggleLiveConsent(activeChat.id, a, b),
                  )}
                  <ChatPanel
                    key={activeChat.id}
                    sessionId={activeChat.id}
                    sessionStatus={activeChat.status}
                    currentRole="student"
                  />
                </article>
              ) : (
                chatSessions && (
                  <article className="stack">
                    <label>
                      {ar ? "موضوع الجلسة" : "Session topic"}
                      <input
                        value={topic}
                        onChange={(e) => setTopic(e.target.value)}
                      />
                    </label>
                    <p>{t("privacyDefault")}</p>
                    {consent(shareName, shareGrades, (a, b) => {
                      setShareName(a);
                      setShareGrades(b);
                    })}
                    <button
                      className="primary"
                      disabled={chatBusy || syncFailed}
                      onClick={startAdvisorChat}
                    >
                      {ar ? "طلب جلسة" : "Request session"}
                    </button>
                  </article>
                )
              )}
              {unratedCompleted && (
                <article className="stack">
                  <h2>
                    {t("ratingTitle")} · <bdi>{unratedCompleted.topic}</bdi>
                  </h2>
                  <div className="actions">
                    {[1, 2, 3, 4, 5].map((value) => (
                      <button
                        type="button"
                        key={value}
                        aria-pressed={value === rating.value}
                        onClick={() => {
                          setRatingDraft({ ...rating, value });
                          setRatedId(null);
                        }}
                      >
                        {value} ★
                      </button>
                    ))}
                  </div>
                  <textarea
                    aria-label={t("ratingTitle")}
                    value={rating.text}
                    onChange={(e) => {
                      setRatingDraft({ ...rating, text: e.target.value });
                      setRatedId(null);
                    }}
                  />
                  <button
                    className="primary"
                    disabled={chatBusy || !rating.value}
                    onClick={submitRating}
                  >
                    {t("submitRating")}
                  </button>
                </article>
              )}
            </>
          )}
          {advisorSubTab === "archive" && (
            <>
              {ratedId != null && (
                <p role="status">
                  {ar
                    ? "تم حفظ التقييم ونقل الجلسة إلى الأرشيف."
                    : "Rating saved and session moved to archive."}
                </p>
              )}
              {selectedArchive && (
                <article className="stack">
                  <div className="row">
                    <h2>
                      <bdi>{selectedArchive.topic}</bdi>
                    </h2>
                    <button
                      type="button"
                      className="plain"
                      onClick={() => setSelectedArchiveId(null)}
                    >
                      {ar ? "إغلاق" : "Close"}
                    </button>
                  </div>
                  <div className="row">
                    <small>
                      <Timestamp value={selectedArchive.completed_at} />
                    </small>
                    {selectedArchive.my_rating ? (
                      <em>
                        <Bidi>{selectedArchive.my_rating} / 5 ★</Bidi>
                      </em>
                    ) : (
                      <em>{ar ? "غير مقيّمة" : "Not rated"}</em>
                    )}
                  </div>
                  {selectedArchive.my_rating_description && (
                    <p dir="auto">{selectedArchive.my_rating_description}</p>
                  )}
                  <ChatPanel
                    key={selectedArchive.id}
                    sessionId={selectedArchive.id}
                    sessionStatus="completed"
                    currentRole="student"
                  />
                </article>
              )}
              {completedSessions.length ? (
                completedSessions.map((s) => (
                  <button
                    type="button"
                    className="plain row"
                    key={s.id}
                    aria-pressed={selectedArchive?.id === s.id}
                    onClick={() =>
                      setSelectedArchiveId((cur) => (cur === s.id ? null : s.id))
                    }
                  >
                    <div>
                      <strong>
                        <bdi>{s.topic}</bdi>
                      </strong>
                      <small>
                        <Timestamp value={s.completed_at} />
                      </small>
                    </div>
                    <em>
                      {s.my_rating ? (
                        <Bidi>{s.my_rating} / 5 ★</Bidi>
                      ) : ar ? (
                        "غير مقيّمة"
                      ) : (
                        "Not rated"
                      )}
                    </em>
                  </button>
                ))
              ) : (
                <p>
                  {ar
                    ? "لا توجد جلسات سابقة في الأرشيف بعد."
                    : "No past advising sessions yet."}
                </p>
              )}
            </>
          )}
        </>
      )}
      <ConfirmModal
        open={deleteTarget !== null}
        destructive
        busy={busy}
        title={ar ? "حذف الخطة الدراسية" : "Delete study plan"}
        message={
          ar
            ? `هل أنت متأكد من حذف الخطة «${deleteTarget?.name ?? ""}»؟ لا يمكن التراجع عن هذا الإجراء.`
            : `Are you sure you want to delete "${deleteTarget?.name ?? ""}"? This action cannot be undone.`
        }
        confirmLabel={ar ? "حذف الخطة" : "Delete plan"}
        cancelLabel={ar ? "إلغاء" : "Cancel"}
        onCancel={() => {
          if (!busy) setDeleteTarget(null);
        }}
        onConfirm={() => {
          if (!deleteTarget) return;
          const targetId = deleteTarget.id;
          run(async () => {
            try {
              await handleDeletePlan(targetId);
              setUploadStatus("");
            } finally {
              setDeleteTarget(null);
            }
          });
        }}
      />
    </Desk>
  );
}
const grades: Record<string, string> = {
  "A+": "أ+",
  A: "أ",
  "A-": "أ-",
  "B+": "ب+",
  B: "ب",
  "B-": "ب-",
  "C+": "ج+",
  C: "ج",
  "C-": "ج-",
  "D+": "د+",
  D: "د",
  F: "هـ",
  W: "منسحب",
  I: "غير مكتمل",
  P: "ناجح",
  T: "منقول",
  TR: "منقول",
  IN_PROGRESS: "تدرس",
  EXEMPT: "معفى",
  "تدرس/هـ": "تدرس/هـ",
};
const gradeCode = (row: PlanCourse) =>
  row.status === "retaking_failed"
    ? "تدرس/هـ"
    : row.grade ||
      (
        {
          in_progress: "IN_PROGRESS",
          exempt: "EXEMPT",
          withdrawn: "W",
          incomplete: "I",
        } as Record<string, string>
      )[row.status] ||
      "";
function gradeLabel(row: PlanCourse, ar: boolean) {
  const g = gradeCode(row);
  return ar
    ? grades[g] || g
    : g === "تدرس/هـ"
      ? "Retaking after F"
      : g.replace("_", " ");
}
function PlanRows({
  rows,
  update,
}: {
  rows: PlanCourse[];
  update: (v: PlanCourse[]) => void;
}) {
  const { lang } = useI18n(),
    ar = lang === "ar";
  const headers = ar
    ? [
        "اعتماد",
        "رمز المادة",
        "اسم المادة",
        "الساعات",
        "العلامة أو الحالة",
        "الفصل",
      ]
    : [
        "Include",
        "Course code",
        "Course name",
        "Credits",
        "Grade or status",
        "Term",
      ];
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((c, i) => {
            function edit(change: Partial<PlanCourse>) {
              update(rows.map((r, j) => (i === j ? { ...r, ...change } : r)));
            }
            const grade = gradeCode(c);
            return (
              <tr
                className={
                  c.needs_confirmation ? "ocr-needs-confirmation" : undefined
                }
                key={i}
              >
                <td data-label={headers[0]}>
                  {!!c.needs_confirmation && (
                    <strong className="review-label">
                      {ar ? "راجع البيانات" : "Review"}
                    </strong>
                  )}
                  <input
                    aria-label={headers[0]}
                    type="checkbox"
                    checked={!!c.include_in_kb}
                    onChange={(e) => edit({ include_in_kb: e.target.checked })}
                  />
                </td>
                <td data-label={headers[1]}>
                  <input
                    aria-label={headers[1]}
                    dir="ltr"
                    value={c.catalog_code || c.raw_code}
                    onChange={(e) =>
                      edit({
                        catalog_code: e.target.value,
                        raw_code: e.target.value,
                      })
                    }
                  />
                </td>
                <td data-label={headers[2]}>
                  <input
                    aria-label={headers[2]}
                    dir="auto"
                    value={c.name}
                    onChange={(e) => edit({ name: e.target.value })}
                  />
                </td>
                <td data-label={headers[3]}>
                  <input
                    aria-label={headers[3]}
                    type="number"
                    min={0}
                    value={c.credits}
                    onChange={(e) => edit({ credits: +e.target.value })}
                  />
                </td>
                <td data-label={headers[4]}>
                  <select
                    aria-label={headers[4]}
                    value={grade}
                    onChange={(e) =>
                      edit({
                        grade: e.target.value,
                        status:
                          e.target.value === "تدرس/هـ"
                            ? "retaking_failed"
                            : "unknown",
                      })
                    }
                  >
                    {!grades[grade] && (
                      <option value={grade}>{grade || "—"}</option>
                    )}
                    {Object.keys(grades).map((g) => (
                      <option key={g} value={g}>
                        {g === "تدرس/هـ" || g.includes("_") || g === "EXEMPT"
                          ? gradeLabel({ ...c, grade: g, status: "" }, ar)
                          : "⁦" + g + "⁩ / " + grades[g]}
                      </option>
                    ))}
                  </select>
                </td>
                <td data-label={headers[5]}>
                  <input
                    aria-label={headers[5]}
                    dir="ltr"
                    value={c.term}
                    onChange={(e) => edit({ term: e.target.value })}
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function planNotices(plan: StudyPlan, ar: boolean) {
  if (!ar) return [...plan.warnings, ...plan.injection_flags];
  const notices = [...(plan.warnings_ar ?? [])];
  if (plan.warnings.length > notices.length) {
    const codes = plan.courses
      .filter((c) => c.needs_confirmation)
      .map((c) => c.raw_code);
    notices.push(
      "توجد بيانات تحتاج إلى مراجعة. تحقق من رموز المواد والعلامات والساعات قبل الاعتماد. " +
        codes.join("، "),
    );
    if (
      plan.gpa_verification?.gpa_mismatch ||
      plan.gpa_verification?.hours_mismatch
    )
      notices.push(plan.gpa_verification.summary_ar);
  }
  if (plan.injection_flags.length)
    notices.push(
      "رصدنا تعليمات غير متوقعة داخل الملف وتجاهلناها. راجع محتوى الخطة.",
    );
  return notices;
}
