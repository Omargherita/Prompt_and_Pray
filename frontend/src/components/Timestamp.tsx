import { useI18n } from "@/lib/i18n";

const formats = {
  ar: new Intl.DateTimeFormat("ar-JO", {
    dateStyle: "medium",
    timeStyle: "short",
  }),
  en: new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  }),
};

export function Timestamp({ value }: { value?: string | null }) {
  const { lang } = useI18n();
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return (
    <time dateTime={value}>
      <bdi>{formats[lang].format(date)}</bdi>
    </time>
  );
}
