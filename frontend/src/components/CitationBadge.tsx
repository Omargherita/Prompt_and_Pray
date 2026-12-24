import type { Citation } from "@/lib/types";
import { useI18n } from "@/lib/i18n";
import { Bidi } from "./BidiText";
export function CitationList({ citations }: { citations: Citation[] }) {
  const { t, lang } = useI18n();
  if (!citations?.length) return null;
  return (
    <details className="sources">
      <summary>
        {t("sourceCitations")} <Bidi>({citations.length})</Bidi>
      </summary>
      {citations.map((c, i) => (
        <blockquote key={i}>
          <strong>
            {t("articleLabel")} <Bidi>{c.article}</Bidi>
            {c.page != null && (
              <>
                {" "}
                / {t("pageLabel")} <Bidi>{c.page}</Bidi>
              </>
            )}
          </strong>
          {c.verified_verbatim && (
            <small>{lang === "ar" ? "نص موثّق" : "Verified quotation"}</small>
          )}
          <p dir="auto">{c.quote}</p>
        </blockquote>
      ))}
    </details>
  );
}
