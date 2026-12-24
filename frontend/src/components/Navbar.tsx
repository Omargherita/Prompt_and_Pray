"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { Globe, LogOut, ShieldCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { User } from "@/lib/types";

export function Navbar({ user }: { user: User | null }) {
  const { lang, toggleLang, t } = useI18n();
  const router = useRouter();

  const handleLogout = async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    router.push("/");
  };

  const roleLabel =
    user?.role === "admin"
      ? t("roleAdmin")
      : user?.role === "advisor"
      ? t("roleAdvisor")
      : t("roleStudent");

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border)] bg-[var(--surface)]/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[var(--accent)] text-[var(--accent-ink)] font-bold text-sm">
            <span className="text-[11px] font-extrabold tracking-tight" aria-hidden="true">HU</span>
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-sm sm:text-base font-bold text-[var(--ink)]">
              <span className="hidden sm:inline">{t("appName")}</span>
              <span className="sm:hidden">{lang === "ar" ? "مرشد التسجيل" : "Registration"}</span>
            </h1>
            <div className="text-[11px] leading-tight text-[var(--ink-muted)]">{t("universityName")}</div>
            <div className="hidden sm:flex items-center gap-1.5 text-[11px] text-[var(--ok)]">
              <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">{t("offlineBadge")}</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-3 shrink-0">
          {user && (
            <div className="hidden md:flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-1 text-xs">
              <span className="font-semibold text-[var(--ink)]"><bdi>{user.full_name}</bdi></span>
              <span className="text-[var(--ink-muted)]">•</span>
              <span className="text-[var(--ink-secondary)]">{roleLabel}</span>
            </div>
          )}

          <button
            type="button"
            onClick={toggleLang}
            className="btn-secondary inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium"
            aria-label="Toggle language"
          >
            <Globe className="w-3.5 h-3.5" />
            <span>{lang === "ar" ? "EN" : "عربي"}</span>
          </button>

          {user && (
            <button
              type="button"
              aria-label={t("logout")}
              onClick={handleLogout}
              className="btn-secondary inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">{t("logout")}</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
