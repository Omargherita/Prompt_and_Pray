"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Lock, Shield, Sparkles, UserCheck } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { User } from "@/lib/types";
import { Bidi } from "@/components/BidiText";

const DEMO_USERS = [
  { labelAr: "مشرف التسجيل (Admin)", labelEn: "Registration Admin", email: "admin@northfield.edu", pw: "Admin123!", note: "Upload KB • Ratings • PII Logs" },
  { labelAr: "مرشد أكاديمي (Advisor)", labelEn: "Union Advisor", email: "advisor@northfield.edu", pw: "Advisor123!", note: "1-on-1 Chat • No Uploads" },
  { labelAr: "سارة محمود (s1001)", labelEn: "Sara Mahmoud (s1001)", email: "sara@northfield.edu", pw: "Student123!", note: "GPA 2.87 • 50 hrs" },
  { labelAr: "ليث عمران (s1002)", labelEn: "Laith Omran (s1002)", email: "laith@northfield.edu", pw: "Student123!", note: "GPA 3.45 • 79 hrs (21 cr eligible)" },
  { labelAr: "جود رامي (s1003 إنذار)", labelEn: "Jude Rami (s1003 Probation)", email: "jude@northfield.edu", pw: "Student123!", note: "GPA 1.45 • Max 12 hrs" },
  { labelAr: "ريم خالد (التقرير البديل)", labelEn: "Reem Khaled (report-sample)", email: "reem@northfield.edu", pw: "Student123!", note: "GPA 2.83 • 110 hrs • Seats" },
];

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
        <div className="grid gap-8 lg:grid-cols-12 lg:items-start">
          {/* Left / Start column: Summary + Quick Demo Accounts */}
          <div className="lg:col-span-7 space-y-6">
            <div className="space-y-3">
              <div className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-3 py-1 text-xs font-medium text-[var(--ink-secondary)]">
                <Sparkles className="w-3.5 h-3.5 text-[var(--ok)]" />
                <span>Northfield University • 2026-2</span>
              </div>
              <h2 className="text-3xl sm:text-4xl font-bold tracking-tight text-[var(--ink)]">
                {t("appName")}
              </h2>
              <p className="text-sm sm:text-base text-[var(--ink-secondary)] leading-relaxed max-w-2xl">
                {t("appTagline")}
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="card p-4 space-y-1">
                <Shield className="w-5 h-5 text-[var(--ok)]" />
                <div className="text-sm font-semibold">{lang === "ar" ? "حجب PII محلياً" : "Local PII Masking"}</div>
                <p className="text-xs text-[var(--ink-muted)]">
                  {lang === "ar" ? "طمس ترويسة الخطة محلياً قبل أي معالجة" : "Header masked locally before OCR/AI"}
                </p>
              </div>
              <div className="card p-4 space-y-1">
                <Lock className="w-5 h-5 text-[var(--info)]" />
                <div className="text-sm font-semibold">{lang === "ar" ? "قواعد R1–R9 حتمية" : "Deterministic R1–R9"}</div>
                <p className="text-xs text-[var(--ink-muted)]">
                  {lang === "ar" ? "صفر تخمين في الحسابات أو التعارض" : "Zero LLM involved in math or rules"}
                </p>
              </div>
              <div className="card p-4 space-y-1">
                <UserCheck className="w-5 h-5 text-[var(--warn)]" />
                <div className="text-sm font-semibold">{lang === "ar" ? "خصوصية بموافقة" : "Consent by Default"}</div>
                <p className="text-xs text-[var(--ink-muted)]">
                  {lang === "ar" ? "الاسم والعلامات مخفية عن المرشد افتراضياً" : "Name & grades hidden from advisor"}
                </p>
              </div>
            </div>

            <div className="card p-5 space-y-3">
              <h3 className="text-sm font-semibold text-[var(--ink)]">{t("demoAccounts")}</h3>
              <div className="grid gap-2.5 sm:grid-cols-2">
                {DEMO_USERS.map((u) => (
                  <button
                    key={u.email}
                    type="button"
                    disabled={loading}
                    onClick={() => quickLogin(u.email, u.pw)}
                    className="flex flex-col items-start rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-3 text-start transition hover:border-[var(--border-strong)] hover:bg-[var(--surface)]"
                  >
                    <span className="text-xs font-semibold text-[var(--ink)]">
                      {lang === "ar" ? u.labelAr : u.labelEn}
                    </span>
                    <Bidi className="text-[11px] text-[var(--ink-muted)] mt-0.5">{u.email}</Bidi>
                    <span className="text-[11px] text-[var(--ok)] mt-1">{u.note}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Right / End column: Login / Register Form */}
          <div className="lg:col-span-5">
            <div className="card p-6 space-y-5">
              <div className="flex rounded-lg bg-[var(--surface-subtle)] p-1 text-xs font-medium">
                <button
                  type="button"
                  onClick={() => setMode("login")}
                  className={`flex-1 rounded-md py-2 ${
                    mode === "login" ? "bg-[var(--surface)] shadow-xs text-[var(--ink)]" : "text-[var(--ink-muted)]"
                  }`}
                >
                  {t("login")}
                </button>
                <button
                  type="button"
                  onClick={() => setMode("register")}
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
                      <label className="text-xs font-medium text-[var(--ink-secondary)]">{t("fullName")}</label>
                      <input
                        className="input-field w-full"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-medium text-[var(--ink-secondary)]">{t("universityId")}</label>
                      <input
                        className="input-field w-full"
                        dir="ltr"
                        value={universityId}
                        onChange={(e) => setUniversityId(e.target.value)}
                        placeholder="2026-0001"
                      />
                    </div>
                  </>
                )}

                <div className="space-y-1">
                  <label className="text-xs font-medium text-[var(--ink-secondary)]">{t("email")}</label>
                  <input
                    className="input-field w-full"
                    type="email"
                    dir="ltr"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@northfield.edu"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium text-[var(--ink-secondary)]">{t("password")}</label>
                  <input
                    className="input-field w-full"
                    type="password"
                    dir="ltr"
                    required
                    value={password}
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

              <p className="text-[11px] text-center text-[var(--ink-muted)]">{t("advisoryNotice")}</p>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
