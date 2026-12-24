"use client";

import React, { useEffect, useRef, useState } from "react";
import { Send } from "lucide-react";
import { apiFetch, getWsUrl } from "@/lib/api";
import type { ChatMessage, Role } from "@/lib/types";
import { useI18n } from "@/lib/i18n";

export function ChatPanel({
  sessionId,
  sessionStatus,
  currentRole,
}: {
  sessionId: number;
  sessionStatus: "waiting" | "active" | "completed";
  currentRole: Role;
}) {
  const { lang, t } = useI18n();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadMessages = async () => {
    try {
      const data = await apiFetch<{ messages: ChatMessage[] }>(
        `/api/chat/sessions/${sessionId}/messages`
      );
      setMessages(data.messages);
    } catch {
      // ignore transient errors
    }
  };

  useEffect(() => {
    loadMessages();
    const wsUrl = getWsUrl(sessionId);
    if (!wsUrl) return;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          if (data.type === "message") {
            setMessages((prev) =>
              prev.some((m) => m.id === data.id) ? prev : [...prev, data as ChatMessage]
            );
          }
        } catch {
          // ignore
        }
      };
    } catch {
      // REST fallback remains active
    }
    const poll = window.setInterval(loadMessages, 4000);
    return () => {
      window.clearInterval(poll);
      ws?.close();
    };
  }, [sessionId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }, [messages.length]);

  const sendMsg = async (e: React.FormEvent) => {
    e.preventDefault();
    const content = draft.trim();
    if (!content || sessionStatus === "completed") return;
    setSending(true);
    try {
      // Persist via REST (which also broadcasts over WS to both sides)
      const res = await apiFetch<{ message: ChatMessage }>(
        `/api/chat/sessions/${sessionId}/messages`,
        { method: "POST", body: JSON.stringify({ content }) }
      );
      setMessages((prev) =>
        prev.some((m) => m.id === res.message.id) ? prev : [...prev, res.message]
      );
      setDraft("");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="flex flex-col rounded-xl border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
      <div className="h-72 overflow-y-auto p-3 space-y-2 bg-[var(--surface-subtle)]/40">
        {messages.length === 0 && (
          <p className="text-center text-xs text-[var(--ink-muted)] py-10">
            {lang === "ar" ? "لا توجد رسائل بعد." : "No messages yet."}
          </p>
        )}
        {messages.map((m) => {
          const mine = m.sender_role === currentRole;
          return (
            <div key={m.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-[80%] rounded-xl px-3 py-2 text-xs leading-relaxed ${
                  mine
                    ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                    : "bg-[var(--surface)] border border-[var(--border)] text-[var(--ink)]"
                }`}
              >
                <div className="text-xs font-semibold mb-0.5">{m.sender_role === "advisor" ? t("roleAdvisor") : m.sender_role === "student" ? t("roleStudent") : t("roleAdmin")}</div>
                <p dir="auto" className="whitespace-pre-wrap">{m.content}</p>
              </div>
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>
      <form onSubmit={sendMsg} className="flex items-center gap-2 border-t border-[var(--border)] p-2.5">
        <input
          type="text"
          dir="auto"
          aria-label={lang === "ar" ? "رسالتك" : "Your message"}
          className="input-field flex-1"
          disabled={sessionStatus === "completed" || sending}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={
            sessionStatus === "completed"
              ? lang === "ar"
                ? "تم إنهاء الجلسة."
                : "Session completed."
              : lang === "ar"
              ? "اكتب رسالتك..."
              : "Type your message..."
          }
        />
        <button
          type="submit"
          disabled={sessionStatus === "completed" || sending || !draft.trim()}
          className="btn-primary inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium"
        >
          <Send className="w-3.5 h-3.5" />
          <span>{t("send")}</span>
        </button>
      </form>
    </div>
  );
}
