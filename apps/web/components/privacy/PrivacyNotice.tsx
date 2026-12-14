// One privacy notice, for one audience, in one locale. Presentational: the text comes from the
// versioned notice files (lib/privacy/notices.ts), the chrome from the `privacy` catalog.
//
// The DRAFT banner is rendered by this component, not by the text file, so no notice can be shown
// without it. The notice's `lang`/`dir` follow the locale it is written in.
import Link from "next/link";

import { directionOf, type Locale } from "@/lib/i18n/config";
import type { Translator } from "@/lib/i18n/translate";
import { noticeHref, noticeText, type NoticeAudience, type PrivacyNotice as Notice } from "@/lib/privacy/notices";

export function DraftBanner({ t }: { t: Translator }) {
  return (
    <div
      role="note"
      data-testid="privacy-draft-banner"
      style={{
        display: "grid",
        gap: "var(--space-1)",
        padding: "var(--space-3)",
        border: "2px solid var(--color-danger)",
        borderRadius: "var(--radius-md)",
      }}
    >
      <strong>{t("privacy.draftTitle")}</strong>
      <span style={{ fontSize: "var(--font-size-body-min)" }}>{t("privacy.draftBody")}</span>
    </div>
  );
}

export function PrivacyNotice({
  notice,
  audience,
  locale,
  t,
}: {
  notice: Notice;
  audience: NoticeAudience;
  locale: Locale;
  t: Translator;
}) {
  const text = noticeText(notice, audience, locale);
  const other: NoticeAudience = audience === "guardian" ? "learner" : "guardian";
  return (
    <article lang={locale} dir={directionOf(locale)} style={{ display: "grid", gap: "var(--space-4)" }}>
      <DraftBanner t={t} />
      <header style={{ display: "grid", gap: "var(--space-1)" }}>
        <h1 style={{ margin: 0 }}>{text.title}</h1>
        <p style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>{t("privacy.version", { version: notice.version })}</p>
      </header>
      {text.sections.map((section) => (
        <section key={section.heading} style={{ display: "grid", gap: "var(--space-2)" }}>
          <h2 style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>{section.heading}</h2>
          {section.paragraphs.map((p) => (
            <p key={p} style={{ margin: 0 }}>
              {p}
            </p>
          ))}
        </section>
      ))}
      <p style={{ margin: 0 }}>
        <Link href={noticeHref(notice.version, other)}>
          {t(other === "guardian" ? "privacy.otherAudienceGuardian" : "privacy.otherAudienceLearner")}
        </Link>
      </p>
    </article>
  );
}
