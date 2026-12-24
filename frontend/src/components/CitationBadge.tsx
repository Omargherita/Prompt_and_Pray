"use client";

import React, { useState } from "react";
import { BookOpen, CheckCircle2, ChevronDown, ChevronUp } from "lucide-react";
import type { Citation } from "@/lib/types";
import { useI18n } from "@/lib/i18n";

export function CitationList({ citations }: { citations: Citation[] }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);

  if (!citations || citations.length === 0) return null;

  return (
    <div className="mt-2">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] underline-offset-2 hover:underline"
      >
        <BookOpen className="w-3.5 h-3.5" />
        <span>
          {t("sourceCitations")} ({citations.length})
        </span>
        {open ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          {citations.map((cit, idx) => (
            <div
              key={`${cit.article}-${idx}`}
              className="rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5 text-xs"
            >
              <div className="flex flex-wrap items-center gap-2 font-semibold text-[var(--ink)] mb-1">
                <span>
                  {t("articleLabel")} {cit.article}
                </span>
                {cit.page !== null && (
                  <span className="text-[var(--ink-muted)] font-normal">
                    • {t("pageLabel")} {cit.page}
                  </span>
                )}
                {cit.verified_verbatim && (
                  <span className="inline-flex items-center gap-1 text-[var(--ok)] font-normal">
                    <CheckCircle2 className="w-3 h-3" /> Verbatim
                  </span>
                )}
              </div>
              <p className="text-[var(--ink-secondary)] leading-relaxed" dir="rtl">
                «{cit.quote}»
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
