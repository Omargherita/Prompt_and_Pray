"use client";
import { Timestamp } from "@/components/Timestamp";

import React, { useEffect, useState } from "react";

import { Desk } from "@/components/Desk";
import { useWorkspace } from "@/lib/workspace";
import { datasetLabel } from "@/lib/datasetLabel";

import { Bidi } from "@/components/BidiText";
import { apiFetch } from "@/lib/api";

import { AiSettings } from "@/components/AiSettings";
import type { Dataset } from "@/lib/types";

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

interface CatalogCourse {
  id: number;
  code: string;
  name: string;
  credits: number;
  category: string;
  prerequisites: string[];
  equivalent_codes: string[];
}

interface TimetableSection {
  id: number;
  course_code: string;
  section_no: string;
  days: string;
  start_time: string;
  end_time: string;
  room: string;
  instructor: string;
  seats_left: number | null;
  term: string;
}

const asList = (value: unknown) =>
  Array.isArray(value) ? value.map(String) : value ? [String(value)] : [];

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
  const [previewTab, setPreviewTab] = useState<"catalog" | "timetable">(
    "catalog",
  );
  const [previewSearch, setPreviewSearch] = useState("");
  const [catalog, setCatalog] = useState<CatalogCourse[]>([]);
  const [timetable, setTimetable] = useState<TimetableSection[]>([]);
  const [previewMsg, setPreviewMsg] = useState<{
    ok: boolean;
    text: string;
  } | null>(null);
  const loadAll = async () => {
    const [dsRes, rRes, logRes] = await Promise.all([
      apiFetch<{ datasets: Dataset[] }>("/api/admin/datasets"),
      apiFetch<{
        summary: { average_rating: number | null };
        ratings: RatingRow[];
      }>("/api/admin/ratings"),
      apiFetch<{ logs: OutboundAiLog[] }>(
        "/api/admin/outbound-ai-logs?limit=25",
      ),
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
  };

  useEffect(() => {
    if (user) run(loadAll);
  }, [user]);
  useEffect(() => {
    if (!user || !selectedDs) return;
    run(async () => {
      const [catalogRes, timetableRes] = await Promise.all([
        apiFetch<{ courses: CatalogCourse[] }>(
          `/api/admin/datasets/${selectedDs}/catalog`,
        ),
        apiFetch<{ sections: TimetableSection[] }>(
          `/api/admin/datasets/${selectedDs}/timetable`,
        ),
      ]);
      setCatalog(
        (catalogRes.courses ?? []).map((course) => ({
          ...course,
          prerequisites: asList(course.prerequisites),
          equivalent_codes: asList(course.equivalent_codes),
        })),
      );
      setTimetable(timetableRes.sections ?? []);
      setPreviewMsg(null);
    });
  }, [user, selectedDs]);
  const terms = ar
    ? { first: "أول", second: "ثاني", summer: "صيفي" }
    : { first: "First", second: "Second", summer: "Summer" };
  const ds = datasets.find((d) => d.id === selectedDs);
  const empty = ar ? "لا توجد سجلات بعد" : "No records yet";
  return (
    <Desk
      {...{ user, busy, error, index, select }}
      items={
        ar
          ? [
              "مصادر التسجيل",
              "تقييمات الإرشاد",
              "سجل الخصوصية",

              "إعدادات وكيل الذكاء الاصطناعي وواجهة API",
            ]
          : [
              "Registration data",
              "Advisor feedback",
              "Privacy log",

              "AI Agent & API Config",
            ]
      }
    >
      {index === 0 && (
        <>
          <article className="stack semester">
            <label>
              {ar ? "الفصل الدراسي" : "Semester"}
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
                <span>
                  <Bidi>{ds.term}</Bidi>
                  {ds.semester_type && " · " + terms[ds.semester_type]}
                </span>
                {ds.is_default ? (
                  <strong>{ar ? "الفصل الافتراضي" : "Default semester"}</strong>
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
                    {ar ? "تعيين كفصل افتراضي" : "Set default"}
                  </button>
                )}
              </div>
            )}
            <details>
              <summary>{ar ? "إنشاء فصل جديد" : "Create semester"}</summary>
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
                <label>
                  {ar ? "نوع الفصل" : "Semester type"}
                  <select name="semester_type" required defaultValue="">
                    <option value="" disabled>
                      {ar ? "اختر نوع الفصل" : "Select semester type"}
                    </option>
                    {Object.entries(terms).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                {["label_ar", "label_en", "term"].map((name, i) => (
                  <label key={name}>
                    {
                      (ar
                        ? ["الاسم بالعربية", "الاسم بالإنجليزية", "رمز الفصل"]
                        : ["Arabic name", "English name", "Term code"])[i]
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
          <div className="guide-note">
            <em>
              {ar
                ? "دليل التسجيل في الجامعة الهاشمية مُضمّن على الخادم"
                : "The HU Registration Guide is bundled on the server"}
            </em>
          </div>
          {ds && (
            <article className="stack uploads">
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
          {ds && (
            <article className="stack preview-editor">
              <div className="row">
                <h2>{ar ? "معاينة وتحرير البيانات" : "Preview & edit data"}</h2>
                <span>{ar ? "الفصل المحدد" : "Selected semester"}: <Bidi>{ds.term}</Bidi></span>
              </div>
              <div className="row" role="tablist" aria-label={ar ? "نوع البيانات" : "Data type"}>
                <div className="segments">
                  {(["catalog", "timetable"] as const).map((tab) => (
                    <button
                      key={tab}
                      type="button"
                      aria-pressed={previewTab === tab}
                      onClick={() => {
                        setPreviewTab(tab);
                        setPreviewSearch("");
                        setPreviewMsg(null);
                      }}
                    >
                      {tab === "catalog"
                        ? ar
                          ? "دليل المواد"
                          : "Catalog"
                        : ar
                          ? "جدول الشعب"
                          : "Timetable"}
                    </button>
                  ))}
                </div>
                <input
                  value={previewSearch}
                  onChange={(e) => setPreviewSearch(e.target.value)}
                  placeholder={ar ? "بحث..." : "Search..."}
                  aria-label={ar ? "بحث" : "Search"}
                />
              </div>
              {previewTab === "catalog" ? (
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        {["Code", "Name", "Credits", "Category", "Prerequisites", "Equivalent codes", ""].map((heading, i) => (
                          <th key={heading || i}>
                            {ar
                              ? ["الرمز", "اسم المادة", "الساعات", "الفئة", "المتطلبات السابقة", "الرموز المكافئة", ""][i]
                              : heading}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {catalog
                        .filter((course) =>
                          [course.code, course.name, course.category]
                            .join(" ")
                            .toLowerCase()
                            .includes(previewSearch.toLowerCase()),
                        )
                        .map((course) => (
                          <tr key={course.id}>
                            {(["code", "name", "credits", "category", "prerequisites", "equivalent_codes"] as const).map((field) => (
                              <td key={field}>
                                <input
                                  type={field === "credits" ? "number" : "text"}
                                  min={field === "credits" ? 0 : undefined}
                                  value={Array.isArray(course[field]) ? course[field].join(", ") : course[field]}
                                  onChange={(e) =>
                                    setCatalog((rows) =>
                                      rows.map((row) =>
                                        row.id !== course.id
                                          ? row
                                          : {
                                              ...row,
                                              [field]: Array.isArray(row[field])
                                                ? e.target.value.split(",").map((item) => item.trim()).filter(Boolean)
                                                : field === "credits"
                                                  ? Number(e.target.value)
                                                  : e.target.value,
                                            },
                                      ),
                                    )
                                  }
                                />
                              </td>
                            ))}
                            <td>
                              <button type="button" onClick={() => setCatalog((rows) => rows.filter((row) => row.id !== course.id))}>
                                {ar ? "حذف" : "Delete"}
                              </button>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        {["Course", "Section", "Days", "Start", "End", "Room", "Instructor", "Seats left", "Term", ""].map((heading, i) => (
                          <th key={heading || i}>
                            {ar
                              ? ["المادة", "الشعبة", "الأيام", "البداية", "النهاية", "القاعة", "المدرس", "المقاعد المتاحة", "الفصل", ""][i]
                              : heading}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {timetable
                        .filter((section) =>
                          [section.course_code, section.section_no, section.room, section.instructor, section.term]
                            .join(" ")
                            .toLowerCase()
                            .includes(previewSearch.toLowerCase()),
                        )
                        .map((section) => (
                          <tr key={section.id}>
                            {(["course_code", "section_no", "days", "start_time", "end_time", "room", "instructor", "seats_left", "term"] as const).map((field) => (
                              <td key={field}>
                                <input
                                  type={field === "seats_left" ? "number" : field.endsWith("time") ? "time" : "text"}
                                  min={field === "seats_left" ? 0 : undefined}
                                  value={section[field] ?? ""}
                                  onChange={(e) =>
                                    setTimetable((rows) =>
                                      rows.map((row) =>
                                        row.id !== section.id
                                          ? row
                                          : { ...row, [field]: field === "seats_left" ? (e.target.value ? Number(e.target.value) : null) : e.target.value },
                                      ),
                                    )
                                  }
                                />
                              </td>
                            ))}
                            <td>
                              <button type="button" onClick={() => setTimetable((rows) => rows.filter((row) => row.id !== section.id))}>
                                {ar ? "حذف" : "Delete"}
                              </button>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="row">
                <button
                  type="button"
                  onClick={() => {
                    if (previewTab === "catalog") {
                      setCatalog((rows) => [...rows, { id: -Date.now(), code: "", name: "", credits: 0, category: "", prerequisites: [], equivalent_codes: [] }]);
                    } else {
                      setTimetable((rows) => [...rows, { id: -Date.now(), course_code: "", section_no: "", days: "", start_time: "", end_time: "", room: "", instructor: "", seats_left: null, term: ds.term }]);
                    }
                  }}
                >
                  {ar ? "+ إضافة صف" : "+ Add row"}
                </button>
                <button
                  type="button"
                  className="primary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const path = `/api/admin/datasets/${selectedDs}/${previewTab}`;
                      await apiFetch(path, {
                        method: "PUT",
                        body: JSON.stringify(previewTab === "catalog" ? { courses: catalog } : { sections: timetable }),
                      });
                      setPreviewMsg({ ok: true, text: ar ? "تم حفظ التغييرات" : "Changes saved" });
                    })
                  }
                >
                  {ar ? "حفظ" : "Save"}
                </button>
                {previewMsg && <span role="status">{previewMsg.text}</span>}
              </div>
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
                <bdi>{r.topic}</bdi> · <Timestamp value={r.created_at} />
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
                  <Timestamp value={l.created_at} /> · <Bidi>{l.purpose}</Bidi>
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
      {index === 3 && <AiSettings />}
    </Desk>
  );
}
