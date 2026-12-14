// Privacy notices: every registered version parses, is marked DRAFT pending counsel in its file and
// on screen, has both audiences in both locales, and claims no compliance; the newest version is
// the one the server records with consent (read from the backend source, so the two cannot drift);
// the consent form's notice state links to the version shown or blocks granting when there is no
// text for it. Rendered to static markup (react-dom/server), as the other component suites are.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { PrivacyNotice } from "@/components/privacy/PrivacyNotice";

import { createTranslator } from "../../i18n/translate";
import {
  AUDIENCES,
  consentNotice,
  getNotice,
  LATEST_NOTICE_VERSION,
  NOTICE_VERSIONS,
  NoticeFormatError,
  noticeHref,
  noticeText,
  parseNotice,
} from "../notices";

const CONSENT_PY = fileURLToPath(
  new URL("../../../../../services/core-api/src/taleem_core/contexts/identity/domain/consent.py", import.meta.url),
);

function serverPolicyVersion(): string {
  const match = /^CURRENT_POLICY_VERSION = "([^"]+)"/m.exec(readFileSync(CONSENT_PY, "utf8"));
  if (!match?.[1]) throw new Error("CURRENT_POLICY_VERSION not found in consent.py");
  return match[1];
}

// Words a draft must never use about itself.
const OVERCLAIMS = /\b(compliant|compliance with|complies|GDPR|COPPA|fully lawful|final legal)\b/i;

describe("privacy notices", () => {
  it("has a notice for the version the server records with consent", () => {
    expect(LATEST_NOTICE_VERSION).toBe(serverPolicyVersion());
    expect(getNotice(serverPolicyVersion())).not.toBeNull();
  });

  it("marks every notice as a draft pending counsel, in every audience and locale", () => {
    expect(NOTICE_VERSIONS.length).toBeGreaterThan(0);
    for (const version of NOTICE_VERSIONS) {
      const notice = getNotice(version)!;
      expect(notice.status).toBe("draft");
      expect(notice.statusNote).toMatch(/DRAFT/);
      expect(notice.statusNote).toMatch(/counsel/i);
      for (const audience of AUDIENCES) {
        for (const locale of ["ur", "en"] as const) {
          const text = noticeText(notice, audience, locale);
          expect(text.sections.length).toBeGreaterThan(0);
          const all = [text.title, ...text.sections.flatMap((s) => [s.heading, ...s.paragraphs])].join(" ");
          expect(all).not.toMatch(OVERCLAIMS);
        }
      }
    }
  });

  it("refuses a notice file that is not marked as a draft, or is incomplete", () => {
    const good = structuredClone(getNotice(LATEST_NOTICE_VERSION)!) as unknown as Record<string, unknown>;
    expect(() => parseNotice({ ...good, status: "final" })).toThrow(NoticeFormatError);
    expect(() => parseNotice({ ...good, statusNote: "Approved." })).toThrow(NoticeFormatError);
    const noUrdu = structuredClone(good) as { audiences: { learner: Record<string, unknown> } };
    delete noUrdu.audiences.learner.ur;
    expect(() => parseNotice(noUrdu)).toThrow(NoticeFormatError);
  });

  it("renders the draft banner, the version and the text in the notice's own direction", () => {
    const notice = getNotice(LATEST_NOTICE_VERSION)!;
    for (const [locale, dir] of [
      ["ur", "rtl"],
      ["en", "ltr"],
    ] as const) {
      const t = createTranslator(locale);
      for (const audience of AUDIENCES) {
        const html = renderToStaticMarkup(createElement(PrivacyNotice, { notice, audience, locale, t }));
        expect(html).toContain('data-testid="privacy-draft-banner"');
        expect(html).toContain(t("privacy.draftTitle"));
        expect(html).toContain(LATEST_NOTICE_VERSION);
        expect(html).toContain(`lang="${locale}" dir="${dir}"`);
        expect(html).toContain(noticeText(notice, audience, locale).title);
        const other = audience === "guardian" ? "learner" : "guardian";
        expect(html).toContain(`href="${noticeHref(notice.version, other)}"`);
      }
    }
    expect(createTranslator("en")("privacy.draftTitle")).toMatch(/DRAFT.*counsel/);
  });

  it("tells the consent form which notice it is asking about", () => {
    const version = LATEST_NOTICE_VERSION;
    expect(consentNotice(version)).toEqual({ kind: "shown", version, href: `/privacy/${version}/guardian` });
    // The server asks about a version this build has no text for: granting is disabled.
    expect(consentNotice("2099-01-consent-v9")).toEqual({ kind: "missing", version: "2099-01-consent-v9" });
    // The policy could not be loaded (fallback): no version is claimed.
    expect(consentNotice("")).toEqual({ kind: "unknown" });
    expect(consentNotice(null)).toEqual({ kind: "unknown" });
  });

  it("encodes the version in the notice link", () => {
    expect(noticeHref("a/b", "learner")).toBe("/privacy/a%2Fb/learner");
  });
});
