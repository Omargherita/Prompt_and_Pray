import type { Dataset, Lang } from "./types";

// Keep the benchmark slug stable while presenting the university's real name.
export function datasetLabel(dataset: Dataset, lang: Lang): string {
  if (dataset.slug === "northfield-2026-2") {
    const term = `\u2066${dataset.term}\u2069`;
    return lang === "ar"
      ? `الجامعة الهاشمية — علم الحاسوب ${term}`
      : `HU Computer Science ${term}`;
  }
  return lang === "ar" ? dataset.label_ar : dataset.label_en;
}
