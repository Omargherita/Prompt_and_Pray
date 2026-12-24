import Login from "./Login";

// Keep synthetic logins out of client chunks and prerendered props unless explicitly enabled.
const DEMO_USERS = [
  { labelAr: "مشرف التسجيل", labelEn: "Registration Admin", role: "roleAdmin", email: "admin@northfield.edu", pw: "Admin123!", noteAr: "إدارة البيانات", note: "Datasets" },
  { labelAr: "مرشد أكاديمي", labelEn: "Academic advisor", role: "roleAdvisor", email: "advisor@northfield.edu", pw: "Advisor123!", noteAr: "جلسات الإرشاد", note: "Sessions" },
  { labelAr: "سارة محمود (s1001)", labelEn: "Sara Mahmoud (s1001)", role: "roleStudent", email: "sara@northfield.edu", pw: "Student123!", noteAr: "معدل 2.87", note: "GPA 2.87" },
  { labelAr: "ليث عمران (s1002)", labelEn: "Laith Omran (s1002)", role: "roleStudent", email: "laith@northfield.edu", pw: "Student123!", noteAr: "معدل 3.45", note: "GPA 3.45" },
  { labelAr: "جود رامي (s1003 إنذار)", labelEn: "Jude Rami (s1003 Probation)", role: "roleStudent", email: "jude@northfield.edu", pw: "Student123!", noteAr: "إنذار أكاديمي", note: "Max 12 credits" },
  { labelAr: "ريم خالد (التقرير البديل)", labelEn: "Reem Khaled (report-sample)", role: "roleStudent", email: "reem@northfield.edu", pw: "Student123!", noteAr: "معدل 2.83", note: "GPA 2.83" },
] as const;

export default function HomePage() {
  const demo = process.env.NEXT_PUBLIC_ENABLE_DEMO_ACCOUNTS === "true";
  return <Login accounts={demo ? DEMO_USERS : []} />;
}
