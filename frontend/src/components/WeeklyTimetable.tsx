"use client";

import React from "react";
import { Clock, MapPin, User as UserIcon } from "lucide-react";
import type { SectionInfo } from "@/lib/types";
import { useI18n } from "@/lib/i18n";
import { Bidi } from "./BidiText";

const DAYS = [
  { key: "Sun", ar: "الأحد", en: "Sun" },
  { key: "Mon", ar: "الإثنين", en: "Mon" },
  { key: "Tue", ar: "الثلاثاء", en: "Tue" },
  { key: "Wed", ar: "الأربعاء", en: "Wed" },
  { key: "Thu", ar: "الخميس", en: "Thu" },
  { key: "Sat", ar: "السبت", en: "Sat" },
];

const START_HOUR = 8;
const END_HOUR = 21;
const TOTAL_MINS = (END_HOUR - START_HOUR) * 60;

export function WeeklyTimetable({ sections }: { sections: SectionInfo[] }) {
  const { lang, t } = useI18n();
  const timed = sections.filter((s) => s.start_min !== null && s.end_min !== null && s.days);
  const untimed = sections.filter((s) => s.start_min === null || s.end_min === null || !s.days);

  const visibleDays = DAYS.filter(
    (d) => d.key !== "Sat" || timed.some((s) => s.days.split("|").includes("Sat"))
  );

  const hours = Array.from({ length: END_HOUR - START_HOUR + 1 }, (_, i) => START_HOUR + i);

  return (
    <div className="space-y-4">
      <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--surface)]">
        <div className="min-w-[680px]">
          <div
            className="grid border-b border-[var(--border)] bg-[var(--surface-subtle)] text-xs font-semibold"
            style={{ gridTemplateColumns: `64px repeat(${visibleDays.length}, minmax(0, 1fr))` }}
          >
            <div className="p-2 text-center text-[var(--ink-muted)]">
              <Clock className="w-3.5 h-3.5 mx-auto" />
            </div>
            {visibleDays.map((d) => (
              <div key={d.key} className="p-2 text-center border-s border-[var(--border)]">
                {lang === "ar" ? d.ar : d.en}
              </div>
            ))}
          </div>

          <div
            className="relative grid"
            style={{
              gridTemplateColumns: `64px repeat(${visibleDays.length}, minmax(0, 1fr))`,
              height: "560px",
            }}
          >
            {/* Time axis */}
            <div className="relative border-e border-[var(--border)] bg-[var(--surface-subtle)]/50">
              {hours.map((hr) => {
                const topPct = (((hr - START_HOUR) * 60) / TOTAL_MINS) * 100;
                return (
                  <div
                    key={hr}
                    className="absolute inset-x-0 -translate-y-2 text-center text-[10px] text-[var(--ink-muted)]"
                    style={{ top: `${topPct}%` }}
                  >
                    <Bidi>{`${String(hr).padStart(2, "0")}:00`}</Bidi>
                  </div>
                );
              })}
            </div>

            {/* Day columns */}
            {visibleDays.map((d) => {
              const daySecs = timed.filter((s) =>
                s.days
                  .split("|")
                  .map((x) => x.trim())
                  .includes(d.key)
              );
              return (
                <div key={d.key} className="relative border-s border-[var(--border)]">
                  {hours.map((hr) => {
                    const topPct = (((hr - START_HOUR) * 60) / TOTAL_MINS) * 100;
                    return (
                      <div
                        key={hr}
                        className="absolute inset-x-0 border-t border-dashed border-[var(--border)]"
                        style={{ top: `${topPct}%` }}
                      />
                    );
                  })}
                  {daySecs.map((sec) => {
                    const start = Math.max(START_HOUR * 60, sec.start_min ?? 0);
                    const end = Math.min(END_HOUR * 60, sec.end_min ?? start + 60);
                    const topPct = ((start - START_HOUR * 60) / TOTAL_MINS) * 100;
                    const heightPct = Math.max(5.5, ((end - start) / TOTAL_MINS) * 100);
                    const isCond = sec.status === "conditional";
                    const isHard = (sec.difficulty ?? 2) >= 4;
                    const bgClass = isCond
                      ? "bg-[var(--warn-soft)] border-[var(--warn-border)] text-[var(--warn)]"
                      : isHard
                      ? "bg-[var(--info-soft)] border-[var(--info-border)] text-[var(--info)]"
                      : "bg-[var(--ok-soft)] border-[var(--ok-border)] text-[var(--ok)]";

                    return (
                      <div
                        key={`${sec.code}-${sec.section}-${d.key}`}
                        className={`absolute inset-x-1 overflow-hidden rounded-lg border p-1.5 text-[10px] leading-tight shadow-xs ${bgClass}`}
                        style={{ top: `${topPct}%`, height: `${heightPct}%` }}
                        title={`${sec.code} - ${sec.name || sec.timetable_name} (${sec.start_time}-${sec.end_time})`}
                      >
                        <div className="font-bold truncate">
                          <Bidi>{sec.code}</Bidi> · #{sec.section}
                        </div>
                        <div className="truncate font-medium text-[var(--ink)]">
                          {sec.name || sec.timetable_name}
                        </div>
                        <div className="truncate text-[var(--ink-secondary)]">
                          <Bidi>{`${sec.start_time}–${sec.end_time}`}</Bidi>
                        </div>
                      </div>
                    );
                  })}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Untimed courses — never dropped! */}
      {untimed.length > 0 && (
        <div className="rounded-xl border border-[var(--info-border)] bg-[var(--info-soft)] p-3">
          <div className="text-xs font-semibold text-[var(--info)] mb-2">{t("noTimeCourses")}</div>
          <div className="flex flex-wrap gap-2">
            {untimed.map((sec) => (
              <div
                key={`${sec.code}-${sec.section}`}
                className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs"
              >
                <Bidi className="font-semibold">{sec.code}</Bidi> — {sec.name || sec.timetable_name} (
                {sec.credits} cr)
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Detailed section table */}
      <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
        <table className="w-full text-xs">
          <thead className="bg-[var(--surface-subtle)] text-[var(--ink-secondary)]">
            <tr>
              <th className="p-2.5 text-start">Code</th>
              <th className="p-2.5 text-start">{lang === "ar" ? "المادة" : "Course"}</th>
              <th className="p-2.5 text-start">{lang === "ar" ? "الشعبة" : "Sec"}</th>
              <th className="p-2.5 text-start">{lang === "ar" ? "الأيام والوقت" : "Days / Time"}</th>
              <th className="p-2.5 text-start">{lang === "ar" ? "المدرس / القاعة" : "Instructor / Room"}</th>
              <th className="p-2.5 text-start">{t("seatsLabel")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]">
            {sections.map((s) => (
              <tr key={`${s.code}-${s.section}`} className="bg-[var(--surface)]">
                <td className="p-2.5">
                  <Bidi className="font-semibold">{s.code}</Bidi>
                </td>
                <td className="p-2.5">
                  <div className="font-medium">{s.name || s.timetable_name}</div>
                  <div className="flex gap-1.5 mt-0.5 text-[10px]">
                    <span className="text-[var(--ink-muted)]">{s.credits} cr</span>
                    {(s.difficulty ?? 2) >= 4 && (
                      <span className="rounded bg-[var(--warn-soft)] px-1.5 text-[var(--warn)]">
                        {t("hardCourse")} {s.difficulty}/5
                      </span>
                    )}
                    {s.status === "conditional" && (
                      <span className="rounded bg-[var(--info-soft)] px-1.5 text-[var(--info)]">
                        {t("conditional")}
                      </span>
                    )}
                  </div>
                </td>
                <td className="p-2.5">
                  <Bidi>{s.section}</Bidi>
                </td>
                <td className="p-2.5">
                  {s.start_time ? (
                    <span>
                      <Bidi>{s.days.replaceAll("|", " ")}</Bidi>{" "}
                      <Bidi className="text-[var(--ink-muted)]">{`${s.start_time}–${s.end_time}`}</Bidi>
                    </span>
                  ) : (
                    <span className="text-[var(--ink-muted)]">—</span>
                  )}
                </td>
                <td className="p-2.5 text-[var(--ink-secondary)]">
                  {s.instructor && (
                    <div className="flex items-center gap-1">
                      <UserIcon className="w-3 h-3 shrink-0" />
                      <span className="truncate max-w-[180px]">{s.instructor}</span>
                    </div>
                  )}
                  {s.room && (
                    <div className="flex items-center gap-1 text-[11px] text-[var(--ink-muted)]">
                      <MapPin className="w-3 h-3 shrink-0" />
                      <span className="truncate max-w-[180px]">{s.room}</span>
                    </div>
                  )}
                </td>
                <td className="p-2.5">
                  {s.seats_known ? (
                    s.seats && s.seats > 0 ? (
                      <span className="text-[var(--ok)] font-medium">{s.seats}</span>
                    ) : (
                      <span className="text-[var(--danger)] font-medium">{t("seatsFull")}</span>
                    )
                  ) : (
                    <span className="text-[var(--ink-muted)]">{t("seatsUnknown")}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
