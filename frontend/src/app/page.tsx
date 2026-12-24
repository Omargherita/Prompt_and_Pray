"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Campus } from "@/components/Campus";
import { Navbar } from "@/components/Navbar";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { User } from "@/lib/types";

const DEMO_USERS = [
  { labelAr: "مشرف التسجيل", labelEn: "Registration Admin", role: "roleAdmin", email: "admin@northfield.edu", pw: "Admin123!", noteAr: "إدارة البيانات", note: "Datasets" },
  { labelAr: "مرشد أكاديمي", labelEn: "Academic advisor", role: "roleAdvisor", email: "advisor@northfield.edu", pw: "Advisor123!", noteAr: "جلسات الإرشاد", note: "Sessions" },
  { labelAr: "سارة محمود (s1001)", labelEn: "Sara Mahmoud (s1001)", role: "roleStudent", email: "sara@northfield.edu", pw: "Student123!", noteAr: "معدل 2.87", note: "GPA 2.87" },
  { labelAr: "ليث عمران (s1002)", labelEn: "Laith Omran (s1002)", role: "roleStudent", email: "laith@northfield.edu", pw: "Student123!", noteAr: "معدل 3.45", note: "GPA 3.45" },
  { labelAr: "جود رامي (s1003 إنذار)", labelEn: "Jude Rami (s1003 Probation)", role: "roleStudent", email: "jude@northfield.edu", pw: "Student123!", noteAr: "إنذار أكاديمي", note: "Max 12 credits" },
  { labelAr: "ريم خالد (التقرير البديل)", labelEn: "Reem Khaled (report-sample)", role: "roleStudent", email: "reem@northfield.edu", pw: "Student123!", noteAr: "معدل 2.83", note: "GPA 2.83" },
] as const;

// Seeded quick-login credentials are for trusted local/demo environments only.
// Keep the production bundle free of this convenience UI unless explicitly enabled.
const SHOW_DEMO_ACCOUNTS = process.env.NEXT_PUBLIC_ENABLE_DEMO_ACCOUNTS === "true";

export default function HomePage() {
  const { lang, t } = useI18n();
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [universityId, setUniversityId] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const goByRole = (u: User) => {
    if (u.role === "admin") router.push("/admin");
    else if (u.role === "advisor") router.push("/advisor");
    else router.push("/student");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const endpoint = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const payload =
        mode === "login"
          ? { email, password }
          : { email, password, full_name: fullName, university_id: universityId, preferred_lang: lang };
      const res = await apiFetch<{ user: User }>(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      goByRole(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const quickLogin = async (demoEmail: string, demoPw: string) => {
    setError("");
    setLoading(true);
    try {
      const res = await apiFetch<{ user: User }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: demoEmail, password: demoPw }),
      });
      goByRole(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar user={null} />

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 sm:py-12">
        <div className="entry">
          <section className="term">
            <div>
              <bdi>{t("universityName")}</bdi>
              <h2>{lang === "ar" ? "خطّط لفصلك الدراسي" : "Plan your semester"}</h2>
              <p>{t("appTagline")}</p>
            </div>
            <Campus />
          </section>
          <section className="access">
            <div className="space-y-5">
              <div className="flex rounded-lg bg-[var(--surface-subtle)] p-1 text-xs font-medium">
                <button
                  type="button"
                  aria-pressed={mode === "login"} onClick={() => setMode("login")}
                  className={`flex-1 rounded-md py-2 ${
                    mode === "login" ? "bg-[var(--surface)] shadow-xs text-[var(--ink)]" : "text-[var(--ink-muted)]"
                  }`}
                >
                  {t("login")}
                </button>
                <button
                  type="button"
                  aria-pressed={mode === "register"} onClick={() => setMode("register")}
                  className={`flex-1 rounded-md py-2 ${
                    mode === "register" ? "bg-[var(--surface)] shadow-xs text-[var(--ink)]" : "text-[var(--ink-muted)]"
                  }`}
                >
                  {t("register")}
                </button>
              </div>

              <form onSubmit={handleSubmit} className="space-y-4">
                {mode === "register" && (
                  <>
                    <div className="space-y-1">
                      <label htmlFor="fullName" className="text-sm font-medium">{t("fullName")}</label>
                      <input
                        className="input-field w-full"
                        required
                        id="fullName" value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <label htmlFor="universityId" className="text-sm font-medium">{t("universityId")}</label>
                      <input
                        className="input-field w-full"
                        dir="ltr"
                        id="universityId" value={universityId}
                        onChange={(e) => setUniversityId(e.target.value)}
                        placeholder="2026-0001"
                      />
                    </div>
                  </>
                )}

                <div className="space-y-1">
                  <label htmlFor="email" className="text-sm font-medium">{t("email")}</label>
                  <input
                    className="input-field w-full"
                    type="email"
                    dir="ltr"
                    required
                    id="email" value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@hu.edu.jo"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="password" className="text-sm font-medium">{t("password")}</label>
                  <input
                    className="input-field w-full"
                    type="password"
                    dir="ltr"
                    required
                    id="password" value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>

                {error && (
                  <div className="rounded-lg border border-[var(--danger-border)] bg-[var(--danger-soft)] p-2.5 text-xs text-[var(--danger)]">
                    {error}
                  </div>
                )}

                <button type="submit" disabled={loading} className="btn-primary w-full py-2.5 text-sm font-semibold">
                  {loading ? "..." : mode === "login" ? t("login") : t("register")}
                </button>
              </form>

              <p className="text-xs text-center text-[var(--ink-muted)]">{t("advisoryNotice")}</p>
            </div>
          </section>
        </div>
        {SHOW_DEMO_ACCOUNTS && (
          <section className="roster">
            <h2>{t("demoAccounts")}</h2>
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-x-8">
              {DEMO_USERS.map((u) => (
                <button key={u.email} disabled={loading} onClick={() => quickLogin(u.email, u.pw)}>
                  <span>
                    <strong>{lang === "ar" ? u.labelAr : u.labelEn}</strong>
                    <bdi>{t(u.role)}</bdi>
                  </span>
                  <small><bdi>{lang === "ar" ? u.noteAr : u.note}</bdi></small>
                </button>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
