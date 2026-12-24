import type { Metadata } from "next";
import { IBM_Plex_Sans_Arabic, Figtree } from "next/font/google";
import { I18nProvider } from "@/lib/i18n";
import "./globals.css";

const arabicFont = IBM_Plex_Sans_Arabic({
  subsets: ["arabic", "latin"],
  weight: ["400", "500", "600"],
  variable: "--font-arabic",
});

const latinFont = Figtree({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-latin",
});

export const metadata: Metadata = {
  title: "The Hashemite University | المرشد الذكي للتسجيل في الجامعة الهاشمية",
  description:
    "Plan your semester, compare sections and consult your academic advisor at The Hashemite University.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="ar"
      dir="rtl"
      suppressHydrationWarning
      className={`${arabicFont.variable} ${latinFont.variable}`}
    >
      <body className="hu" suppressHydrationWarning>
        <I18nProvider>{children}</I18nProvider>
      </body>
    </html>
  );
}
