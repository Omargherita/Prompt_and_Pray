import {
  BookOpen,
  ListChecks,
  CalendarDays,
  GitBranch,
  MessagesSquare,
  History,
  Database,
  Star,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import type { ReactNode } from "react";
import type { User } from "@/lib/types";
import { Navbar } from "./Navbar";
import { useI18n } from "@/lib/i18n";
export function Desk({
  user,
  items,
  index,
  select,
  children,
  error,
  busy,
}: {
  user: User | null;
  items: string[];
  index: number;
  select: (i: number) => void;
  children: ReactNode;
  error: string;
  busy: boolean;
}) {
  const { t, lang } = useI18n();
  const icons = user
    ? {
        student: [
          BookOpen,
          ListChecks,
          CalendarDays,
          GitBranch,
          MessagesSquare,
        ],
        advisor: [MessagesSquare, History],
        admin: [Database, Star, ShieldCheck, SlidersHorizontal],
      }[user.role]
    : [];
  const shortLabels =
    user &&
    (lang === "ar"
      ? {
          student: ["خطتي", "المواد", "جدولي", "ماذا لو؟", "مرشد"],
          admin: ["الفصول", "التقييم", "الخصوصية", "الوكيل"],
          advisor: ["الجلسات", "المكتملة"],
        }
      : {
          student: ["Plan", "Courses", "Week", "What if?", "Advisor"],
          admin: ["Terms", "Ratings", "Privacy", "AI"],
          advisor: ["Sessions", "History"],
        })[user.role];
  const role =
    user &&
    t(
      (
        {
          admin: "roleAdmin",
          student: "roleStudent",
          advisor: "roleAdvisor",
        } as const
      )[user.role],
    );
  return (
    <>
      <Navbar user={user} />
      <main className="wrap desk">
        {user && (
          <nav aria-label={role ?? undefined}>
            {items.map((name, i) => {
              const Icon = icons[i];
              return (
                <button
                  key={i}
                  title={name}
                  aria-label={name}
                  aria-current={index === i ? "page" : undefined}
                  onClick={() => {
                    select(i);
                    window.scrollTo(0, 0);
                  }}
                >
                  <Icon aria-hidden="true" strokeWidth={2.4} />
                  <span className="full-name">{name}</span>
                  <span className="short-name">{shortLabels?.[i]}</span>
                </button>
              );
            })}
          </nav>
        )}
        <section className="workspace" aria-busy={busy}>
          <div className="heading">
            <small>{role}</small>
            <h1>{items[index]}</h1>
            {error && (
              <p role="alert" dir="auto">
                {error}
              </p>
            )}
            {busy && (
              <small role="status">
                {lang === "ar" ? "جارٍ التنفيذ…" : "Working…"}
              </small>
            )}
          </div>
          {user && children}
        </section>
      </main>
    </>
  );
}
