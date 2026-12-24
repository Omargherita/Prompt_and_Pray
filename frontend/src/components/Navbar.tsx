"use client";
import { Languages, LogOut } from "lucide-react";
import { useState } from "react";
import { useI18n } from "@/lib/i18n";
import { apiFetch } from "@/lib/api";
import type { User } from "@/lib/types";

export function Navbar({ user }: { user: User | null }) {
  const { lang, t, toggleLang } = useI18n();
  const [error, setError] = useState(false);
  async function signOut() {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
      location.replace("/");
    } catch {
      setError(true);
    }
  }
  return (
    <header className="mast">
      <div className="wrap row">
        <div className="brand">
          <svg viewBox="0 0 52 56" width="48" height="52" aria-hidden="true">
            <path fill="currentColor" d="M3 3h46v29q0 12-23 22Q3 44 3 32Z" />
            <g stroke="white" fill="none" strokeWidth="3">
              <path d="M13 35V14m11 0v21M13 25h11m6-11v16q0 9 10 1V14" />
              <path stroke="var(--accent-light)" d="M11 9h31" />
            </g>
          </svg>
          <div>
            <strong>{t("universityName")}</strong>
            <small>
              {lang === "ar" ? "الإرشاد والتسجيل" : "Advising and registration"}
            </small>
          </div>
        </div>
        <div className="actions">
          {user && <bdi className="identity">{user.full_name}</bdi>}
          <button className="plain" onClick={toggleLang}>
            <Languages aria-hidden="true" />
            {lang === "ar" ? "English" : "عربي"}
          </button>
          {user && (
            <button
              className="plain"
              aria-label={t("logout")}
              onClick={signOut}
            >
              <LogOut />
              <span className="identity">{t("logout")}</span>
            </button>
          )}
        </div>
      </div>
      {error && (
        <p role="alert">
          {lang === "ar"
            ? "تعذر الخروج. حاول مجدداً."
            : "Sign out failed. Try again."}
        </p>
      )}
    </header>
  );
}
