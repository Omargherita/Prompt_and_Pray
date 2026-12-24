"use client";

import { useI18n } from "@/lib/i18n";
import React, { useEffect, useState } from "react";

import { Desk } from "@/components/Desk";
import { useWorkspace } from "@/lib/workspace";
import { datasetLabel } from "@/lib/datasetLabel";

import { Bidi } from "@/components/BidiText";
import { CitationList } from "@/components/CitationBadge";
import { WeeklyTimetable } from "@/components/WeeklyTimetable";
import { ChatPanel } from "@/components/ChatPanel";
import { apiFetch, errorText } from "@/lib/api";

import type {
  BuildScheduleResponse,
  ChatSession,
  Citation,
  Dataset,
  EligibilityCourse,
  PlanCourse,
  StudyPlan,
} from "@/lib/types";

type Tab = "plan" | "eligible" | "schedule" | "guide" | "whatif" | "advisor";

export default function StudentPage() {
  const { user, ar, lang, t, busy, error, run, setError } =
    useWorkspace("student");
  const [tab, setTab] = useState<Tab>("plan");

  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [plans, setPlans] = useState<StudyPlan[]>([]);
  const [pendingPlan, setPendingPlan] = useState<StudyPlan | null>(null);
  const [editRows, setEditRows] = useState<PlanCourse[]>([]);
  const [uploadStatus, setUploadStatus] = useState<string>("");
  const [uploadErr, setUploadErr] = useState<string>("");
  const [uploading, setUploading] = useState(false);

  const [eligible, setEligible] = useState<EligibilityCourse[]>([]);
  const [eligFilter, setEligFilter] = useState<string>("all");

  const [customPrompt, setCustomPrompt] = useState<string | null>(null);
  const [optCredits, setOptCredits] = useState("15");
  const [optNo8, setOptNo8] = useState(true);
  const [optThuFree, setOptThuFree] = useState(true);
  const parts = [
    lang === "ar"
      ? `بدي أسجل ${optCredits} ساعة هالفصل`
      : `I want ${optCredits} credit hours`,
  ];
  if (optNo8)
    parts.push(lang === "ar" ? "وما بدي محاضرات الساعة 8" : "no 8 AM lectures");
  if (optThuFree)
    parts.push(
      lang === "ar" ? "والخميس فاضي إذا بتقدر" : "Thursday free if possible",
    );
  const prompt = customPrompt ?? parts.join(lang === "ar" ? "، " : ", ");

  const [gpaScale, setGpaScale] = useState<"northfield_4_0" | "jordan_4_0">(
    "northfield_4_0",
  );
  const [liveVerify, setLiveVerify] = useState<
    StudyPlan["gpa_verification"] | null
  >(null);
  const [schedResult, setSchedResult] = useState<BuildScheduleResponse | null>(
    null,
  );
  const [schedRankIdx, setSchedRankIdx] = useState(0);
  const [schedLoading, setSchedLoading] = useState(false);
  const [schedErr, setSchedErr] = useState("");

  const [guideQ, setGuideQ] = useState("");
  const [guideAns, setGuideAns] = useState<{
    covered: boolean;
    answer_ar: string;
    answer_en: string;
    results: Citation[];
    referral_citation?: Citation;
  } | null>(null);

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

  const confirmedPlan = plans.find((p) => p.status === "confirmed") || null;
  useEffect(() => {
    setLiveVerify(null);
    setGpaScale("northfield_4_0");
  }, [confirmedPlan?.id]);

  const refreshAll = async () => {
    const [dsRes, pRes] = await Promise.all([
      apiFetch<{ datasets: Dataset[] }>("/api/student/datasets"),
      apiFetch<{ plans: StudyPlan[] }>("/api/student/plans"),
    ]);
    setDatasets(dsRes.datasets);
    setPlans(pRes.plans);
    setSchedResult(null);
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
      const eRes = await apiFetch<{ courses: EligibilityCourse[] }>(
        "/api/student/what-can-i-take",
      );
      setEligible(eRes.courses);
    } else {
      setEligible([]);
    }
  };

  useEffect(() => {
    if (user) run(refreshAll);
  }, [user]);
  const handlePlanUpload = async (file: File | null, dsId?: number) => {
    if (!file) return;
    setUploadErr("");
    setUploadStatus("");
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (dsId) fd.append("dataset_id", String(dsId));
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
      setUploadErr(errorText(err, lang));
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
    setSchedErr("");
    setSchedResult(null);
    setSchedLoading(true);
    try {
      const res = await apiFetch<BuildScheduleResponse>(
        "/api/student/build-schedule",
        {
          method: "POST",
          body: JSON.stringify({ prompt, lang }),
        },
      );
      setSchedResult(res);
      setSchedRankIdx(0);
    } catch (err) {
      setSchedErr(errorText(err, lang));
    } finally {
      setSchedLoading(false);
    }
  };

  const askGuide = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guideQ.trim()) return;
    const res = await apiFetch<typeof guideAns>("/api/student/ask-guide", {
      method: "POST",
      body: JSON.stringify({ question: guideQ }),
    });
    setGuideAns(res);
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

  const [search, setSearch] = useState(""),
    [ds, setDs] = useState("");
  if (!user) return <p role="status">{error || "…"}</p>;

  const st = confirmedPlan?.standing_detail;
  const dataset = datasets.find(
    (d) => d.id === (confirmedPlan?.dataset_id ?? user.active_dataset_id),
  );
  const activeChat = chatSessions?.find(
    (s) => s.status === "waiting" || s.status === "active",
  );
  const latestCompleted = chatSessions?.find((s) => s.status === "completed");

  const rating =
    ratingDraft && ratingDraft.id === latestCompleted?.id
      ? ratingDraft
      : {
          id: latestCompleted?.id ?? 0,
          value: latestCompleted?.my_rating ?? 0,
          text: latestCompleted?.my_rating_description ?? "",
        };
  const submitRating = () =>
    saveChat(async () => {
      await apiFetch("/api/student/ratings", {
        method: "POST",
        body: JSON.stringify({
          session_id: rating.id,
          rating: rating.value,
          description: rating.text,
        }),
      });
      setRatedId(rating.id);
    });

  const tabs: Tab[] = [
    "plan",
    "eligible",
    "schedule",
    "guide",
    "whatif",
    "advisor",
  ];
  const labels = [
    t("tabPlan"),
    t("tabEligible"),
    t("tabSchedule"),
    t("tabGuide"),
    t("tabWhatIf"),
    t("tabAdvisor"),
  ];
  const v = liveVerify ?? confirmedPlan?.gpa_verification,
    cmp = v?.comparison;
  const choice = schedResult?.schedules[schedRankIdx];
  const filtered = eligible.filter(
    (c) =>
      (eligFilter === "all" || c.status === eligFilter) &&
      (c.code + " " + c.name)
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const deleteButton = (id: number) => (
    <button
      disabled={busy}
      onClick={() => {
        if (confirm(ar ? "هل تريد حذف هذه الخطة؟" : "Delete this study plan?"))
          run(async () => {
            await handleDeletePlan(id);
            setUploadStatus("");
          });
      }}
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
  const needsPlan =
    !confirmedPlan && ["schedule", "eligible", "whatif"].includes(tab);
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
      {st && (
        <div className="metrics">
          {[
            st.gpa,
            st.completed_hours,
            st.in_progress_hours,
            st.max_credits,
          ].map((n, i) => (
            <div key={i}>
              <small>
                {
                  [
                    t("gpa"),
                    t("completedHours"),
                    t("inProgressHours"),
                    t("maxCredits"),
                  ][i]
                }
              </small>
              <strong>
                <Bidi>{n}</Bidi>
              </strong>
            </div>
          ))}
        </div>
      )}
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
            <article className="stack">
              <h2>{t("uploadPlan")}</h2>
              <label>
                {ar ? "البرنامج الدراسي" : "Program"}
                <select
                  value={
                    ds ||
                    dataset?.id ||
                    datasets.find((d) => d.is_default)?.id ||
                    ""
                  }
                  onChange={(e) => setDs(e.target.value)}
                >
                  {datasets.map((d) => (
                    <option key={d.id} value={d.id}>
                      {datasetLabel(d, lang)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <Bidi>PDF · PNG · JPG</Bidi>
                <input
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png"
                  disabled={uploading || busy}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f)
                      handlePlanUpload(
                        f,
                        Number(ds) ||
                          dataset?.id ||
                          datasets.find((d) => d.is_default)?.id,
                      );
                    e.target.value = "";
                  }}
                />
              </label>
            </article>
          )}
          {uploadErr && <p role="alert">{uploadErr}</p>}
          {uploadStatus && <p role="status">{uploadStatus}</p>}
          {pendingPlan && (
            <article className="stack">
              <h2>
                <bdi>{pendingPlan.original_filename}</bdi>
              </h2>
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
                {deleteButton(pendingPlan.id)}
              </div>
            </article>
          )}
          {confirmedPlan && (
            <article className="stack">
              <div className="row">
                <h2>
                  <bdi>{confirmedPlan.original_filename}</bdi>
                </h2>
                {deleteButton(confirmedPlan.id)}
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
              <div className="actions">
                {(["northfield_4_0", "jordan_4_0"] as const).map((scale, i) => (
                  <button
                    disabled={busy}
                    aria-pressed={gpaScale === scale}
                    key={scale}
                    onClick={() =>
                      run(async () => {
                        setLiveVerify(
                          await apiFetch(
                            "/api/student/plans/" +
                              confirmedPlan.id +
                              "/verify-gpa?scale=" +
                              scale,
                          ),
                        );
                        setGpaScale(scale);
                      })
                    }
                  >
                    {
                      (ar
                        ? ["سلم الخطة", "السلم الأردني"]
                        : ["Plan scale", "Jordanian scale"])[i]
                    }{" "}
                    <Bidi>{v?.dual_scale_comparison[scale]}</Bidi>
                  </button>
                ))}
              </div>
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
                          cmp.computed_gpa,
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
                {deleteButton(p.id)}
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
            <article key={c.code}>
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
                <CitationList citations={c.citations} />
              </details>
            </article>
          ))}
        </>
      )}
      {tab === "schedule" && !needsPlan && (
        <>
          <article>
            <form className="stack" onSubmit={runBuildSchedule}>
              <div className="actions">
                <label>
                  {ar ? "الساعات المطلوبة" : "Target credits"}
                  <select
                    value={optCredits}
                    onChange={(e) => {
                      setOptCredits(e.target.value);
                      setCustomPrompt(null);
                    }}
                  >
                    {[9, 12, 15, 18, 19, 20, 21].map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={optNo8}
                    onChange={(e) => {
                      setOptNo8(e.target.checked);
                      setCustomPrompt(null);
                    }}
                  />
                  {ar ? "بدون محاضرات الثامنة" : "Avoid 8 AM"}
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={optThuFree}
                    onChange={(e) => {
                      setOptThuFree(e.target.checked);
                      setCustomPrompt(null);
                    }}
                  />
                  {ar ? "أفضل الخميس فارغًا" : "Prefer Thursdays off"}
                </label>
              </div>
              <label>
                {t("schedulePlaceholder")}
                <textarea
                  required
                  value={prompt}
                  onChange={(e) => setCustomPrompt(e.target.value)}
                  dir="auto"
                />
              </label>
              <div className="actions">
                <button
                  type="button"
                  onClick={() => {
                    setOptCredits("12");
                    setCustomPrompt(null);
                  }}
                >
                  {ar ? "فصل خفيف" : "Lighter semester"}
                </button>
                <button type="button" onClick={() => setCustomPrompt(null)}>
                  {ar ? "استخدم الخيارات أعلاه" : "Use selected options"}
                </button>
              </div>
              <button className="primary" disabled={schedLoading}>
                {t("buildScheduleBtn")}
              </button>
            </form>
          </article>
          {schedErr && <p role="alert">{schedErr}</p>}
          {schedResult && (
            <article className="stack">
              <h2>{t("understoodTitle")}</h2>
              {schedResult.intent.understood_items.map((x, i) => (
                <p key={i}>
                  <em>{t(x.kind)}</em> {ar ? x.text_ar : x.text_en}
                </p>
              ))}
              {schedResult.intent.injection_flags.length > 0 && (
                <p className="warning">
                  {ar
                    ? schedResult.intent.injection_notice_ar
                    : schedResult.intent.injection_notice_en}
                </p>
              )}
              <p>
                {(ar ? schedResult.notices_ar : schedResult.notices_en).join(
                  " ",
                )}
              </p>
              <p>{schedResult.explanations[lang]}</p>
              <div className="actions">
                {schedResult.schedules.map((s, i) => (
                  <button
                    key={s.rank}
                    aria-pressed={i === schedRankIdx}
                    onClick={() => setSchedRankIdx(i)}
                  >
                    {ar ? "جدول" : "Option"} {s.rank} · {s.total_credits}{" "}
                    {ar ? "ساعة" : "credits"}
                  </button>
                ))}
              </div>
              {choice ? (
                <>
                  <WeeklyTimetable
                    key={schedResult.id + "-" + schedRankIdx}
                    sections={choice.sections}
                  />
                  <CitationList citations={choice.citations} />
                </>
              ) : (
                <p>
                  {ar
                    ? "لا يوجد جدول مطابق. جرّب تخفيف الشروط."
                    : "No matching schedule. Try relaxing a condition."}
                </p>
              )}
            </article>
          )}
        </>
      )}
      {tab === "guide" && (
        <article className="stack">
          <div className="actions">
            {(ar
              ? [
                  "ما أحكام الإنذار الأكاديمي؟",
                  "متى يمكنني إعادة مادة؟",
                  "وين موقف الباصات؟",
                ]
              : [
                  "When am I on probation?",
                  "When can I repeat a course?",
                  "Where is the bus stop?",
                ]
            ).map((q) => (
              <button key={q} onClick={() => setGuideQ(q)}>
                {q}
              </button>
            ))}
          </div>
          <form className="stack" onSubmit={(e) => run(() => askGuide(e))}>
            <textarea
              aria-label={t("tabGuide")}
              required
              dir="auto"
              value={guideQ}
              onChange={(e) => setGuideQ(e.target.value)}
            />
            <button className="primary" disabled={busy}>
              {t("tabGuide")}
            </button>
          </form>
          {guideAns && (
            <>
              <p>{ar ? guideAns.answer_ar : guideAns.answer_en}</p>
              <CitationList
                citations={
                  guideAns.referral_citation
                    ? [guideAns.referral_citation]
                    : guideAns.results
                }
              />
            </>
          )}
        </article>
      )}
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
          {(syncFailed || chatError) && (
            <p role="alert">
              {chatError ||
                (ar
                  ? "تعذر التحديث. نحاول مجددًا."
                  : "Unable to refresh. Retrying.")}
            </p>
          )}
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
          {latestCompleted && (
            <article className="stack">
              <h2>
                {t("ratingTitle")} · <bdi>{latestCompleted.topic}</bdi>
              </h2>
              <div className="actions">
                {[1, 2, 3, 4, 5].map((value) => (
                  <button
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
                disabled={chatBusy || !rating.value}
                onClick={submitRating}
              >
                {t("submitRating")}
              </button>
              {ratedId === rating.id && (
                <small role="status">
                  {ar ? "حُفظ التقييم" : "Rating saved"}
                </small>
              )}
            </article>
          )}
          <Reviews />
        </>
      )}
      <small>{t("advisoryNotice")}</small>
    </Desk>
  );
}
function Reviews() {
  const { lang } = useI18n(),
    ar = lang === "ar";
  const [rows, setRows] = useState<
    {
      id: number;
      requested_credits: number;
      status: string;
      advisor_note: string;
    }[]
  >([]);
  const [error, setError] = useState<unknown>(null),
    [saving, setSaving] = useState(false);
  const path = "/api/student/advisor-reviews";
  async function load() {
    setRows((await apiFetch<{ reviews: typeof rows }>(path)).reviews);
  }
  useEffect(() => {
    load().catch(setError);
  }, []);
  return (
    <article>
      <details>
        <summary>
          {ar ? "طلب تسجيل أكثر من ١٨ ساعة" : "Request more than 18 credits"}
        </summary>
        <form
          className="stack"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget,
              fields = new FormData(form);
            setError(null);
            setSaving(true);
            try {
              await apiFetch(path, {
                method: "POST",
                body: JSON.stringify({
                  reason: fields.get("reason"),
                  requested_credits: Number(fields.get("hours")),
                }),
              });
              form.reset();
              await load();
            } catch (err) {
              setError(err);
            } finally {
              setSaving(false);
            }
          }}
        >
          <label>
            {ar ? "الساعات" : "Credits"}
            <select name="hours">
              {[19, 20, 21].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <label>
            {ar ? "سبب الطلب" : "Reason"}
            <input required name="reason" />
          </label>
          <button disabled={saving}>
            {ar ? "إرسال الطلب" : "Submit request"}
          </button>
        </form>
        {error != null && <p role="alert">{errorText(error, lang)}</p>}
        {rows.map((r) => (
          <p key={r.id}>
            {r.requested_credits} ·{" "}
            {ar
              ? r.status === "pending"
                ? "قيد المراجعة"
                : r.status === "approved"
                  ? "مقبول"
                  : "مرفوض"
              : r.status}{" "}
            <bdi>{r.advisor_note}</bdi>
          </p>
        ))}
      </details>
    </article>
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
              <tr key={i}>
                <td data-label={headers[0]}>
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
  if (!ar)
    return [...plan.warnings, ...plan.questions, ...plan.injection_flags];
  const notices = [...(plan.warnings_ar ?? []), ...(plan.questions_ar ?? [])];
  if (plan.warnings.length + plan.questions.length > notices.length) {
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
