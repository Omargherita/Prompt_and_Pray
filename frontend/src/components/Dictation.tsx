"use client";
import { Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useI18n } from "@/lib/i18n";

// Only expose dictation when the browser supports on-device recognition.
interface Recognition {
  processLocally: boolean;
  lang: string;
  onresult: (event: { results: SpeechRecognitionResultList }) => void;
  onerror: () => void;
  onend: () => void;
  start(): void;
  stop(): void;
  abort(): void;
}
interface Engine {
  new (): Recognition;
}
export function Dictation({ append }: { append: (text: string) => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar",
    locale = ar ? "ar-JO" : "en-US";
  const [ready, setReady] = useState(false),
    [active, setActive] = useState(false),
    [failed, setFailed] = useState(false);
  const engine = useRef<Engine | null>(null);
  const recognition = useRef<Recognition | null>(null);
  useEffect(() => {
    const browser = window as Window & {
      SpeechRecognition?: Engine;
      webkitSpeechRecognition?: Engine;
    };
    const Speech = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
    if (!Speech || !("processLocally" in Speech.prototype)) return;
    if (!navigator.mediaDevices || /HeadlessChrome/.test(navigator.userAgent))
      return;
    let disposed = false;
    navigator.mediaDevices
      .enumerateDevices()
      .then((devices) => {
        if (disposed || !devices.some((device) => device.kind === "audioinput"))
          return;
        engine.current = Speech;
        setReady(true);
      })
      .catch(() => {});
    return () => {
      disposed = true;
      engine.current = null;
      recognition.current?.abort();
      recognition.current = null;
      setReady(false);
      setActive(false);
      setFailed(false);
    };
  }, [locale]);
  if (!ready) return null;
  const title = active
    ? ar
      ? "إيقاف الإملاء"
      : "Stop dictation"
    : ar
      ? "إملاء الرسالة على الجهاز"
      : "Dictate on device";
  return (
    <>
      <button
        type="button"
        className="dictate"
        aria-label={title}
        title={title}
        aria-pressed={active}
        onClick={() => {
          const Speech = engine.current;
          if (!Speech) return;
          if (active) {
            recognition.current?.stop();
            return;
          }
          setFailed(false);
          try {
            const instance = new Speech();
            instance.processLocally = true;
            instance.lang = locale;
            recognition.current = instance;
            instance.onend = () => {
              if (recognition.current === instance) setActive(false);
            };
            instance.onerror = () => {
              if (recognition.current === instance) {
                setFailed(true);
                setActive(false);
              }
            };
            instance.onresult = (e) => {
              if (recognition.current === instance)
                append(e.results[0][0].transcript);
            };
            instance.start();
            setActive(true);
          } catch {
            setFailed(true);
          }
        }}
      >
        {active ? <Square /> : <Mic />}
      </button>
      {failed && (
        <small role="alert">
          {ar
            ? "تعذر الإملاء. تحقق من حزمة اللغة وإذن الميكروفون."
            : "Dictation failed. Check your local language pack and microphone access."}
        </small>
      )}
    </>
  );
}
