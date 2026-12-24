"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import type { Role, User } from "./types";
import { ApiError, apiFetch, errorText } from "./api";
import { useI18n } from "./i18n";

export function useWorkspace(role: Role) {
  const router = useRouter(),
    { lang, t } = useI18n();
  const [user, setUser] = useState<User | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    let live = true;
    apiFetch<{ user: User }>("/api/auth/me")
      .then(({ user }) => {
        if (!live) return;
        if (user.role !== role) router.replace("/" + user.role);
        else setUser(user);
      })
      .catch((e) => {
        if (live) {
          if (e instanceof ApiError && e.status === 401) router.replace("/");
          else setError(e);
        }
      });
    return () => {
      live = false;
    };
  }, [role, router]);
  async function run(task: () => Promise<void>) {
    setError(null);
    setBusy(true);
    try {
      await task();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return {
    user,
    busy,
    run,
    setError,
    error: error ? errorText(error, lang) : "",
    ar: lang === "ar",
    lang,
    t,
  };
}
