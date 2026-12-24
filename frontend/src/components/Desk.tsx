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
  return (
    <>
      <Navbar user={user} />
      <main className="wrap desk">
        <aside>
          <strong>
            {user &&
              t(
                (
                  {
                    admin: "roleAdmin",
                    student: "roleStudent",
                    advisor: "roleAdvisor",
                  } as const
                )[user.role],
              )}
          </strong>
          <nav>
            {items.map((name, i) => (
              <button
                key={i}
                aria-current={i === index ? "page" : undefined}
                onClick={() => select(i)}
              >
                <bdi dir="ltr">{String(i + 1).padStart(2, "0")}</bdi>
                {name}
              </button>
            ))}
          </nav>
        </aside>
        <section className="stack" aria-busy={busy}>
          <h1>{items[index]}</h1>
          {error && <p role="alert">{error}</p>}
          {busy && (
            <small role="status">
              {lang === "ar" ? "جارٍ التنفيذ…" : "Working…"}
            </small>
          )}
          {user && children}
        </section>
      </main>
    </>
  );
}
