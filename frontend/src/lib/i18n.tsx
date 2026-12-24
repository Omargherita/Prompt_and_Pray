"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import type { Lang } from "./types";

const dict = {
  appName: {
    ar: "المرشد الذكي للتسجيل",
    en: "Smart Registration Advisor",
  },
  appTagline: {
    ar: "نظام استشاري ذكي من 3 طبقات يلتزم بالقواعد التسع ويحمي خصوصية الطالب محلياً",
    en: "3-tier advisory system enforcing rules R1–R9 with local privacy-first processing",
  },
  advisoryNotice: {
    ar: "هذا النظام استشاري فقط ولا يسجلك في أي مادة تلقائياً (المادة 19).",
    en: "Advisory only — this system never registers you automatically (Art. 19).",
  },
  offlineBadge: {
    ar: "تشغيل محلي بدون API خارجي",
    en: "Offline Local Engine (No External API)",
  },
  login: { ar: "تسجيل الدخول", en: "Sign In" },
  register: { ar: "إنشاء حساب طالب", en: "Create Student Account" },
  logout: { ar: "خروج", en: "Sign Out" },
  email: { ar: "البريد الإلكتروني", en: "Email" },
  password: { ar: "كلمة المرور", en: "Password" },
  fullName: { ar: "الاسم الكامل", en: "Full Name" },
  universityId: { ar: "الرقم الجامعي", en: "University ID" },
  demoAccounts: { ar: "حسابات تجريبية سريعة", en: "Quick Demo Accounts" },
  roleAdmin: { ar: "مشرف التسجيل", en: "Admin" },
  roleStudent: { ar: "طالب", en: "Student" },
  roleAdvisor: { ar: "مرشد أكاديمي", en: "Advisor" },
  tabPlan: { ar: "الخطة الدراسية", en: "Study Plan" },
  tabEligible: { ar: "ماذا أستطيع أن أسجل؟", en: "What Can I Take?" },
  tabSchedule: { ar: "بناء جدولي", en: "Build My Schedule" },
  tabGuide: { ar: "اسأل الدليل", en: "Ask the Guide" },
  tabWhatIf: { ar: "ماذا لو؟", en: "What If?" },
  tabAdvisor: { ar: "المرشد الأكاديمي", en: "Union Advisor" },
  gpa: { ar: "المعدل التراكمي", en: "GPA" },
  completedHours: { ar: "الساعات المنجزة", en: "Completed Hrs" },
  inProgressHours: { ar: "قيد الدراسة (تدرس)", en: "In Progress" },
  maxCredits: { ar: "الحد الأقصى", en: "Max Load" },
  probation: { ar: "إنذار أكاديمي", en: "Probation" },
  goodStanding: { ar: "منتظم", en: "Good Standing" },
  uploadPlan: { ar: "رفع خطة دراسية (PDF أو صورة)", en: "Upload Study Plan (PDF / Image)" },
  confirmPlan: { ar: "تأكيد الخطة وحفظها في قاعدة المعرفة", en: "Confirm & Save to Knowledge Base" },
  deletePlan: { ar: "حذف الخطة (المادة 20)", en: "Delete Plan (Art. 20)" },
  understoodTitle: { ar: "ما فهمه النظام", en: "What the System Understood" },
  condition: { ar: "شرط إلزامي", en: "Condition" },
  preference: { ar: "تفضيل مرن", en: "Preference" },
  buildScheduleBtn: { ar: "اقترح الجداول", en: "Suggest Schedules" },
  schedulePlaceholder: {
    ar: "مثال: بدي أسجل 15 ساعة هالفصل، وما بدي محاضرات الساعة 8، والخميس فاضي إذا بتقدر",
    en: "e.g., I want 15 credit hours, no 8 o'clock lectures, and Thursday free if you can",
  },
  shareName: { ar: "مشاركة اسمي مع المرشد", en: "Share my name with advisor" },
  shareGrades: { ar: "مشاركة علاماتي وموادي مع المرشد", en: "Share my subject grades with advisor" },
  privacyDefault: {
    ar: "الخصوصية افتراضياً: كلا الخيارين مغلقان ولن يرى المرشد اسمك أو علاماتك دون موافقتك.",
    en: "Privacy by default: both options are OFF; the advisor cannot see your name or grades unless you consent.",
  },
  noTimeCourses: { ar: "مواد بدون وقت محدد (لا تتعارض مع أي محاضرة)", en: "Untimed Courses (clash with nothing)" },
  sourceCitations: { ar: "المصادر والنصوص الحرفية من الدليل", en: "Verbatim Guide Citations" },
  pageLabel: { ar: "صفحة", en: "Page" },
  articleLabel: { ar: "المادة", en: "Article" },
  allowed: { ar: "مسموح", en: "Allowed" },
  conditional: { ar: "مشروط", en: "Conditional" },
  repeatable: { ar: "قابل للإعادة", en: "Repeatable" },
  in_progress: { ar: "تدرس", en: "In Progress" },
  blocked: { ar: "غير مسموح", en: "Blocked" },
  completed: { ar: "مجتازة", en: "Completed" },
  hardCourse: { ar: "صعبة", en: "Hard" },
  seatsLabel: { ar: "المقاعد", en: "Seats" },
  seatsUnknown: { ar: "غير محدد", en: "Unknown" },
  seatsFull: { ar: "ممتلئة (0)", en: "Full (0)" },
  send: { ar: "إرسال", en: "Send" },
  ratingTitle: { ar: "تقييم جلسة الإرشاد", en: "Rate Advisor Session" },
  submitRating: { ar: "إرسال التقييم", en: "Submit Rating" },
  advisorNoUpload: {
    ar: "المرشد الأكاديمي ممنوع من رفع الملفات (مفعل في الواجهة والخادم).",
    en: "Advisors are strictly prohibited from uploading files (enforced in UI & API).",
  },
  acceptSession: { ar: "قبول الجلسة", en: "Accept Session" },
  completeSession: { ar: "إنهاء الجلسة (مكتملة)", en: "Mark Completed" },
} as const;

export type DictKey = keyof typeof dict;

interface I18nCtx {
  lang: Lang;
  dir: "rtl" | "ltr";
  setLang: (l: Lang) => void;
  toggleLang: () => void;
  t: (key: DictKey) => string;
}

const Context = createContext<I18nCtx | null>(null);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>("ar");

  useEffect(() => {
    const saved = window.localStorage.getItem("sra_lang");
    if (saved === "ar" || saved === "en") setLangState(saved);
  }, []);

  useEffect(() => {
    const dir = lang === "ar" ? "rtl" : "ltr";
    document.documentElement.lang = lang;
    document.documentElement.dir = dir;
    window.localStorage.setItem("sra_lang", lang);
  }, [lang]);

  const setLang = (l: Lang) => setLangState(l);
  const toggleLang = () => setLangState((prev) => (prev === "ar" ? "en" : "ar"));
  const t = (key: DictKey) => dict[key][lang];

  return (
    <Context.Provider value={{ lang, dir: lang === "ar" ? "rtl" : "ltr", setLang, toggleLang, t }}>
      {children}
    </Context.Provider>
  );
}

export function useI18n() {
  const ctx = useContext(Context);
  if (!ctx) throw new Error("useI18n must be used inside I18nProvider");
  return ctx;
}
