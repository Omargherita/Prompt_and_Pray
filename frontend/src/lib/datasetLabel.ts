import type { Dataset, Lang } from "./types";

export function datasetLabel(dataset: Dataset, lang: Lang): string {
  const term = dataset.term.trim();
  const localized = lang === "ar" ? dataset.label_ar : dataset.label_en;
  const label = dataset.slug.startsWith("northfield-")
    ? lang === "ar"
      ? "الجامعة الهاشمية — علم الحاسوب"
      : "HU Computer Science"
    : localized.trim() || dataset.label_en || dataset.label_ar || dataset.slug;
  if (!term) return label;
  const isolated = `\u2066${term}\u2069`;
  return label.includes(term)
    ? label.replace(term, isolated)
    : `${label} ${isolated}`;
}
