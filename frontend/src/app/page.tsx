"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Campus } from "@/components/Campus";
import { Navbar } from "@/components/Navbar";
import { apiFetch, errorText } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { User } from "@/lib/types";

export default function HomePage() {
  const { lang, t } = useI18n();
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [registerBy, setRegisterBy] = useState<"university_id" | "email">(
    "university_id",
  );
  const [identifier, setIdentifier] = useState("");
  const [username, setUsername] = useState("");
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
      const endpoint =
        mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const payload =
        mode === "login"
          ? {
              identifier: identifier.trim(),
              password,
            }
          : {
              ...(registerBy === "email"
                ? { email: identifier.trim() }
                : { university_id: universityId.trim() }),
              username: username.trim() || undefined,
              password,
              full_name: fullName,
              preferred_lang: lang,
            };
      const res = await apiFetch<{ user: User }>(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      goByRole(res.user);
    } catch (err) {
      setError(errorText(err, lang));
    } finally {
      setLoading(false);
    }
  };

  const ar = lang === "ar",
    register = mode === "register";
  return (
    <>
      <Navbar user={null} />
      <main className="wrap welcome">
        <div className="entry">
          <section className="poster">
            <div>
              <h1>
                {ar ? "فصلك الدراسي يبدأ هنا" : "Your semester starts here"}
              </h1>
              <p>{t("appTagline")}</p>
            </div>
            <Campus />
          </section>
          <section className="access stack">
            <div className="segments auth-mode">
              {(["login", "register"] as const).map((action) => (
                <button
                  key={action}
                  aria-pressed={mode === action}
                  disabled={loading}
                  onClick={() => {
                    setError("");
                    setMode(action);
                  }}
                >
                  {action === "login"
                    ? t("login")
                    : ar
                      ? "حساب جديد"
                      : "Register"}
                </button>
              ))}
            </div>
            <form className="stack" onSubmit={handleSubmit}>
              {register && (
                <>
                  <div
                    className="segments"
                    role="group"
                    aria-label={ar ? "طريقة التسجيل" : "Registration method"}
                  >
                    {(["university_id", "email"] as const).map((method) => (
                      <button
                        key={method}
                        type="button"
                        aria-pressed={registerBy === method}
                        disabled={loading}
                        onClick={() => {
                          setError("");
                          setRegisterBy(method);
                        }}
                      >
                        {method === "university_id"
                          ? ar
                            ? "بالرقم الجامعي"
                            : "University ID"
                          : ar
                            ? "بالبريد الإلكتروني"
                            : "Email"}
                      </button>
                    ))}
                  </div>
                  <label>
                    {t("fullName")}
                    <input
                      required
                      minLength={2}
                      autoComplete="name"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                    />
                  </label>
                  <label>
                    {t("username")} ({t("optional")})
                    <input
                      dir="ltr"
                      autoComplete="username"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                    />
                  </label>
                </>
              )}
              {register && registerBy === "university_id" ? (
                <label>
                  {t("universityId")}
                  <input
                    dir="ltr"
                    className="ltr-code"
                    required
                    placeholder="20231001"
                    value={universityId}
                    onChange={(e) => setUniversityId(e.target.value)}
                  />
                </label>
              ) : (
                <label>
                  {register ? t("email") : t("identifier")}
                  <input
                    type={register ? "email" : "text"}
                    autoComplete={register ? "email" : "username"}
                    dir="ltr"
                    required
                    placeholder={
                      register
                        ? "name@hu.edu.jo"
                        : ar
                          ? "البريد الإلكتروني أو اسم المستخدم أو الرقم الجامعي"
                          : "Email, Username, or University ID"
                    }
                    value={identifier}
                    onChange={(e) => setIdentifier(e.target.value)}
                  />
                </label>
              )}
              <label>
                {t("password")}
                <input
                  dir="ltr"
                  type="password"
                  required
                  minLength={register ? 6 : undefined}
                  autoComplete={register ? "new-password" : "current-password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </label>
              {error && <p role="alert">{error}</p>}
              <button className="primary" disabled={loading}>
                {loading ? "…" : register ? t("register") : t("login")}
              </button>
            </form>
          </section>
        </div>
      </main>
    </>
  );
}
