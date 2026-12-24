"use client";
import { Dictation } from "./Dictation";
import { ArrowUp } from "lucide-react";
import { Timestamp } from "@/components/Timestamp";
import { useEffect, useRef, useState } from "react";
import { ApiError, apiFetch, getWsUrl, errorText } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { ChatMessage, ChatSession, Role } from "@/lib/types";
export function ChatPanel({
  sessionId,
  sessionStatus,
  currentRole,
}: {
  sessionId: number;
  sessionStatus: ChatSession["status"];
  currentRole: Role;
}) {
  const { lang, t } = useI18n(),
    ar = lang === "ar";
  const [draft, setDraft] = useState(""),
    [sending, setSending] = useState(false),
    [error, setError] = useState<unknown>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]),
    [live, setLive] = useState(false),
    [stale, setStale] = useState(false);
  const feed = useRef<HTMLDivElement>(null);
  const path = `/api/chat/sessions/${sessionId}/messages`;
  function append(items: ChatMessage[]) {
    setMessages((old) =>
      Array.from(
        new Map([...old, ...items].map((m) => [m.id, m])).values(),
      ).sort((a, b) => a.id - b.id),
    );
  }
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let socket: WebSocket | undefined;
    async function refresh() {
      try {
        const res = await apiFetch<{ messages: ChatMessage[] }>(path, {
          signal,
        });
        if (!signal.aborted) {
          append(res.messages);
          setStale(false);
        }
      } catch {
        if (!signal.aborted) setStale(true);
      }
    }
    refresh();
    try {
      socket = new WebSocket(getWsUrl(sessionId));
      socket.onopen = () => setLive(true);
      socket.onclose = () => setLive(false);
      socket.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data);
          if (msg.type === "error") {
            setError(new ApiError(400, msg.error, msg));
            return;
          }
          if (msg.type === "message" && msg.session_id === sessionId)
            append([msg]);
        } catch {
          refresh();
        }
      };
    } catch {
      setLive(false);
    }
    const timer = setInterval(refresh, 4000);
    return () => {
      controller.abort();
      clearInterval(timer);
      socket?.close();
    };
  }, [path, sessionId]);
  useEffect(() => {
    if (feed.current) feed.current.scrollTop = feed.current.scrollHeight;
  }, [messages.length]);
  return (
    <div className="chat stack">
      <small role="status">
        {stale
          ? ar
            ? "تعذر تحديث المحادثة. نحاول مجددًا."
            : "Could not sync messages. Retrying."
          : live
            ? ar
              ? "متصل الآن"
              : "Connected"
            : ar
              ? "تحديث دوري للرسائل"
              : "Checking for new messages"}
      </small>
      <div ref={feed} className="feed" role="log">
        {!messages.length && (
          <p>
            {ar
              ? "ابدأ المحادثة بكتابة سؤالك."
              : "Send a message to start the conversation."}
          </p>
        )}
        {messages.map((m) => (
          <div
            key={m.id}
            className={currentRole === m.sender_role ? "bubble mine" : "bubble"}
          >
            <small>
              {m.sender_role === "advisor"
                ? t("roleAdvisor")
                : m.sender_role === "student"
                  ? t("roleStudent")
                  : t("roleAdmin")}
            </small>
            <p dir="auto">{m.content}</p>
            <small>
              <Timestamp value={m.created_at} />
            </small>
          </div>
        ))}
      </div>
      {error != null && <p role="alert">{errorText(error, lang)}</p>}
      {currentRole === "student" &&
        !draft &&
        !messages.length &&
        sessionStatus !== "completed" && (
          <div className="chat-suggestions">
            {(ar
              ? [
                  "أحتاج مراجعة جدولي",
                  "لدي سؤال عن مادة",
                  "أحتاج مساعدة في خطتي",
                ]
              : [
                  "Review my schedule",
                  "I have a course question",
                  "Help with my plan",
                ]
            ).map((question) => (
              <button key={question} onClick={() => setDraft(question)}>
                {question}
              </button>
            ))}
          </div>
        )}
      <form
        className="actions"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!draft.trim() || sending) return;
          setSending(true);
          setError(null);
          try {
            const res = await apiFetch<{ message: ChatMessage }>(path, {
              method: "POST",
              body: JSON.stringify({ content: draft.trim() }),
            });
            append([res.message]);
            setDraft("");
          } catch (e) {
            setError(e);
          } finally {
            setSending(false);
          }
        }}
      >
        <input
          dir="auto"
          disabled={sending || sessionStatus === "completed"}
          aria-label={ar ? "رسالتك" : "Message"}
          placeholder={ar ? "اكتب رسالتك" : "Type your message..."}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        {!sending && sessionStatus !== "completed" && (
          <Dictation
            append={(text) =>
              setDraft((value) => [value, text].filter(Boolean).join(" "))
            }
          />
        )}
        <button
          className="primary"
          aria-label={t("send")}
          disabled={!draft.trim() || sending || sessionStatus === "completed"}
        >
          <ArrowUp aria-hidden="true" />
        </button>
      </form>
    </div>
  );
}
