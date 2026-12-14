// Privacy notices, one versioned text file per policy version (./notices/<version>.json). Pure.
//
// The version is the one the server records with every consent decision (`policy_version` from
// GET /v1/identity/policy). The consent form shows — and links to — the notice for exactly that
// version, and sends the version back with the grant, so a consent always names the text that was
// on screen (the server refuses a stale one with 409 POLICY_VERSION_CHANGED).
//
// Every notice here is a DRAFT pending privacy counsel: `status` must be "draft" and the screen
// always says so. It describes how the app works; it is not legal text and claims no compliance.
// Adding a version = add its JSON file and register it in NOTICE_FILES below.
import type { Locale } from "../i18n/config";
import v20260901 from "./notices/2026-09-consent-v1.json";

export const AUDIENCES = ["guardian", "learner"] as const;
export type NoticeAudience = (typeof AUDIENCES)[number];

export interface NoticeSection {
  heading: string;
  paragraphs: string[];
}

export interface NoticeText {
  title: string;
  sections: NoticeSection[];
}

export interface PrivacyNotice {
  version: string;
  status: "draft";
  statusNote: string;
  audiences: Record<NoticeAudience, Record<Locale, NoticeText>>;
}

export class NoticeFormatError extends Error {}

const LOCALES: readonly Locale[] = ["ur", "en"];

function isText(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "";
}

function checkText(raw: unknown, where: string): NoticeText {
  const t = raw as Partial<NoticeText> | undefined;
  if (!t || !isText(t.title)) throw new NoticeFormatError(`${where}: missing title`);
  if (!Array.isArray(t.sections) || t.sections.length === 0) {
    throw new NoticeFormatError(`${where}: no sections`);
  }
  for (const [i, s] of t.sections.entries()) {
    if (!isText(s?.heading) || !Array.isArray(s.paragraphs) || s.paragraphs.length === 0 || !s.paragraphs.every(isText)) {
      throw new NoticeFormatError(`${where}: section ${i} needs a heading and paragraphs`);
    }
  }
  return { title: t.title, sections: t.sections.map((s) => ({ heading: s.heading, paragraphs: [...s.paragraphs] })) };
}

/** Validate a notice file. Refuses anything not marked as a draft pending counsel. */
export function parseNotice(raw: unknown): PrivacyNotice {
  const n = raw as Partial<PrivacyNotice> & { audiences?: Record<string, Record<string, unknown>> };
  if (!n || !isText(n.version)) throw new NoticeFormatError("notice: missing version");
  if (n.status !== "draft") throw new NoticeFormatError(`${n.version}: status must be "draft" until counsel signs off`);
  if (!isText(n.statusNote) || !/DRAFT/.test(n.statusNote) || !/counsel/i.test(n.statusNote)) {
    throw new NoticeFormatError(`${n.version}: statusNote must say DRAFT and pending counsel`);
  }
  const audiences = {} as Record<NoticeAudience, Record<Locale, NoticeText>>;
  for (const audience of AUDIENCES) {
    const byLocale = {} as Record<Locale, NoticeText>;
    for (const locale of LOCALES) {
      byLocale[locale] = checkText(n.audiences?.[audience]?.[locale], `${n.version}/${audience}/${locale}`);
    }
    audiences[audience] = byLocale;
  }
  return { version: n.version, status: "draft", statusNote: n.statusNote, audiences };
}

const NOTICE_FILES: readonly unknown[] = [v20260901];

const REGISTRY: ReadonlyMap<string, PrivacyNotice> = new Map(
  NOTICE_FILES.map((raw) => {
    const notice = parseNotice(raw);
    return [notice.version, notice] as const;
  }),
);

/** Every registered notice version, oldest first. */
export const NOTICE_VERSIONS: readonly string[] = [...REGISTRY.keys()];

/** The newest notice this build carries (a unit test pins it to the server's current version). */
export const LATEST_NOTICE_VERSION: string = NOTICE_VERSIONS[NOTICE_VERSIONS.length - 1] ?? "";

export function isAudience(value: unknown): value is NoticeAudience {
  return typeof value === "string" && (AUDIENCES as readonly string[]).includes(value);
}

/** The notice for `version`, or null when this build has no text for it. */
export function getNotice(version: string | null | undefined): PrivacyNotice | null {
  if (!version) return null;
  return REGISTRY.get(version) ?? null;
}

/** One audience's text in the interface locale. Every registered notice has every locale. */
export function noticeText(notice: PrivacyNotice, audience: NoticeAudience, locale: Locale): NoticeText {
  return notice.audiences[audience][locale];
}

/** Where a notice is shown. The consent form links here for the version it is asking about. */
export function noticeHref(version: string, audience: NoticeAudience): string {
  return `/privacy/${encodeURIComponent(version)}/${audience}`;
}

/**
 * What the consent form says about the notice for the server's current `policy_version`:
 * - `shown`: this app has the text; the form links to it and sends `policyVersion` with the grant;
 * - `missing`: the server asks about a version this app has no text for; granting is disabled
 *   (a guardian cannot agree to a notice they cannot read) — withdrawing never is;
 * - `unknown`: the policy could not be loaded (FALLBACK_POLICY has no version); the form behaves as
 *   before — the server stamps its current version on the grant — and shows no link.
 */
export type ConsentNotice =
  | { kind: "shown"; version: string; href: string }
  | { kind: "missing"; version: string }
  | { kind: "unknown" };

export function consentNotice(policyVersion: string | null | undefined): ConsentNotice {
  if (!policyVersion) return { kind: "unknown" };
  if (!getNotice(policyVersion)) return { kind: "missing", version: policyVersion };
  return { kind: "shown", version: policyVersion, href: noticeHref(policyVersion, "guardian") };
}
