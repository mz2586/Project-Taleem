"use client";
// A privacy notice for one version and audience: /privacy/<version>/guardian or .../learner.
// Public (no session, no child data). The consent form links here for the exact version it asks a
// guardian to agree to; the student profile links to the learner version. Every notice is shown as
// a DRAFT pending privacy counsel (see components/privacy/PrivacyNotice.tsx).
import { useParams } from "next/navigation";

import { LanguagePicker } from "@/app/guardian/LanguagePicker";
import { FormError } from "@/components/form";
import { PrivacyNotice } from "@/components/privacy/PrivacyNotice";
import { useLocale } from "@/lib/i18n/useLocale";
import { getNotice, isAudience } from "@/lib/privacy/notices";

function param(value: string | string[] | undefined): string {
  const raw = Array.isArray(value) ? value[0] : value;
  if (!raw) return "";
  try {
    return decodeURIComponent(raw);
  } catch {
    return "";
  }
}

export default function PrivacyNoticePage() {
  const params = useParams<{ version: string; audience: string }>();
  const { t, locale } = useLocale();
  const version = param(params?.version);
  const audience = param(params?.audience);
  const notice = getNotice(version);

  return (
    <main
      style={{
        maxWidth: 720,
        margin: "0 auto",
        padding: "var(--space-6) var(--space-4)",
        display: "grid",
        gap: "var(--space-4)",
        alignContent: "start",
      }}
    >
      <div>
        <LanguagePicker />
      </div>
      {notice && isAudience(audience) ? (
        <PrivacyNotice notice={notice} audience={audience} locale={locale} t={t} />
      ) : (
        <FormError message={t("privacy.notFound")} />
      )}
    </main>
  );
}
