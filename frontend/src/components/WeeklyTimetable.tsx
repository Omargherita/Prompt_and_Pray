import { useState } from "react";
import type { SectionInfo } from "@/lib/types";
import { useI18n } from "@/lib/i18n";
import { Bidi } from "./BidiText";
const days = [
  ["Sun", "الأحد"],
  ["Mon", "الإثنين"],
  ["Tue", "الثلاثاء"],
  ["Wed", "الأربعاء"],
  ["Thu", "الخميس"],
  ["Fri", "الجمعة"],
  ["Sat", "السبت"],
];
export function WeeklyTimetable({ sections }: { sections: SectionInfo[] }) {
  const { lang, t } = useI18n(),
    ar = lang === "ar";
  const [filter, setFilter] = useState("");
  const week = days
    .map(([day, name]) => ({
      day,
      name: ar ? name : day,
      items: sections
        .filter(
          (s) =>
            s.start_min != null &&
            s.end_min != null &&
            s.days?.split(/[|,;\s]+/).includes(day),
        )
        .sort((a, b) => a.start_min! - b.start_min!),
    }))
    .filter((d) => d.items.length);
  const untimed = sections.filter(
    (s) => !week.some((d) => d.items.includes(s)),
  );
  const event = (s: SectionInfo) => (
    <details key={s.code + s.section} className="lesson">
      <summary>
        {s.start_time && (
          <Bidi>
            {s.start_time}–{s.end_time}
          </Bidi>
        )}
        <strong>
          <Bidi>
            {s.code} #{s.section}
          </Bidi>
        </strong>
        <bdi>{s.name || s.timetable_name}</bdi>
        {s.room && (
          <small>
            <bdi>{s.room}</bdi>
          </small>
        )}
        {s.status === "conditional" && (
          <small className="warning">{t("conditional")}</small>
        )}
      </summary>
      <p>
        <bdi>{s.instructor}</bdi>
      </p>
      <small>
        {ar ? "الساعات" : "Credits"} <Bidi>{s.credits ?? "—"}</Bidi>
      </small>
      <small>
        {t("seatsLabel")}{" "}
        {s.seats_known ? s.seats || t("seatsFull") : t("seatsUnknown")}
      </small>
      {(s.difficulty ?? 0) >= 4 && (
        <small>
          {t("hardCourse")} <Bidi>{s.difficulty}/5</Bidi>
        </small>
      )}
    </details>
  );
  return (
    <section className="stack">
      <div className="row">
        <h3>{ar ? "الجدول الأسبوعي" : "Weekly timetable"}</h3>
        <div className="segments days">
          <button aria-pressed={!filter} onClick={() => setFilter("")}>
            {ar ? "الأسبوع" : "Week"}
          </button>
          {week.map((d) => (
            <button
              key={d.day}
              aria-pressed={filter === d.day}
              onClick={() => setFilter(d.day)}
            >
              {d.name}
            </button>
          ))}
        </div>
      </div>
      <div className="week">
        {week
          .filter((d) => !filter || d.day === filter)
          .map((d) => (
            <section key={d.day}>
              <h4>{d.name}</h4>
              {d.items.map(event)}
            </section>
          ))}
      </div>
      {untimed.length > 0 && (
        <div>
          <h4>{t("noTimeCourses")}</h4>
          {untimed.map(event)}
        </div>
      )}
    </section>
  );
}
