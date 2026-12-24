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

export function WeeklyTimetable({ sections }: { sections: SectionInfo[] }) {
  const { lang, t } = useI18n();
  const timed = sections.filter((s) => s.start_min !== null && s.end_min !== null && s.days);
  const untimed = sections.filter((s) => s.start_min === null || s.end_min === null || !s.days);

  const visibleDays = DAYS.map((day) => ({
    ...day,
    classes: timed
      .filter((section) => section.days.split("|").some((key) => key.trim() === day.key))
      .sort((a, b) => a.start_min! - b.start_min!),
  })).filter((day) => day.key !== "Sat" || day.classes.length);

  const startHour = timed.length ? Math.floor(Math.min(...timed.map((s) => s.start_min!)) / 60) : 8;
  const endHour = timed.length ? Math.ceil(Math.max(...timed.map((s) => s.end_min!)) / 60) : 9;
  const totalMins = (endHour - startHour) * 60;
  const hours = Array.from({ length: endHour - startHour + 1 }, (_, i) => startHour + i);

  return (
    <div className="space-y-4">
      <div className="space-y-4 md:hidden">
        {visibleDays.filter((day) => day.classes.length).map((day) => (
          <section key={day.key}>
            <h5 className="font-bold text-[var(--accent)]">{lang === "ar" ? day.ar : day.en}</h5>
            {day.classes.map((sec) => (
              <div key={`${sec.code}-${sec.section}`} className="border-b border-[var(--border)] py-2 text-sm">
                <div className="flex flex-wrap justify-between gap-1 font-semibold">
                  <Bidi>{sec.start_time}–{sec.end_time}</Bidi>
                  <Bidi>{sec.code} #{sec.section}</Bidi>
                </div>
                <bdi>{sec.name || sec.timetable_name}</bdi>
                {sec.room && <div className="text-[var(--ink-secondary)]"><Bidi>{sec.room}</Bidi></div>}
                {sec.status === "conditional" && <strong className="text-[var(--warn)]">{t("conditional")}</strong>}
              </div>
            ))}
          </section>
        ))}
      </div>
      {timed.length > 0 && (
      <div className="hidden md:block overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--surface)]">
        <div className="min-w-[680px] pb-3">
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
              height: `${totalMins * 1.4}px`,
            }}
          >
            {/* Time axis */}
            <div className="relative border-e border-[var(--border)] bg-[var(--surface-subtle)]/50">
              {hours.map((hr) => {
                const topPct = (((hr - startHour) * 60) / totalMins) * 100;
                return (
                  <div
                    key={hr}
                    className="absolute inset-x-0 -translate-y-2 text-center text-xs text-[var(--ink-muted)]"
                    style={{ top: `${topPct}%` }}
                  >
                    <Bidi>{`${String(hr).padStart(2, "0")}:00`}</Bidi>
                  </div>
                );
              })}
            </div>

            {/* Day columns */}
            {visibleDays.map((d) => {
              return (
                <div key={d.key} className="relative border-s border-[var(--border)]">
                  {hours.map((hr) => {
                    const topPct = (((hr - startHour) * 60) / totalMins) * 100;
                    return (
                      <div
                        key={hr}
                        className="absolute inset-x-0 border-t border-dashed border-[var(--border)]"
                        style={{ top: `${topPct}%` }}
                      />
                    );
                  })}
                  {d.classes.map((sec) => {
                    const start = Math.max(startHour * 60, sec.start_min ?? 0);
                    const end = Math.min(endHour * 60, sec.end_min ?? start + 60);
                    const topPct = ((start - startHour * 60) / totalMins) * 100;
                    const heightPct = ((end - start) / totalMins) * 100;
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
                        className={`absolute inset-x-1 overflow-hidden rounded-lg border p-1 text-xs leading-tight ${bgClass}`}
                        style={{ top: `${topPct}%`, height: `${heightPct}%` }}
                        title={`${sec.code} - ${sec.name || sec.timetable_name} (${sec.start_time}-${sec.end_time})`}
                      >
                        <div className="font-bold truncate">
                          <Bidi>{sec.code} #{sec.section}</Bidi>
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

      )}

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
        <table className="w-full min-w-[640px] text-sm">
          <thead className="bg-[var(--surface-subtle)] text-[var(--ink-secondary)]">
            <tr>
              <th className="p-2.5 text-start">{lang === "ar" ? "الرمز" : "Code"}</th>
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
                  <div className="flex gap-1.5 mt-0.5 text-xs">
                    <span className="text-[var(--ink-muted)]">{s.credits} cr</span>
                    {(s.difficulty ?? 2) >= 4 && (
                      <span className="rounded bg-[var(--warn-soft)] px-1.5 text-[var(--warn)]">
                        {t("hardCourse")} <Bidi>{s.difficulty}/5</Bidi>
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
                      <span className="truncate max-w-[180px]"><Bidi>{s.room}</Bidi></span>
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
