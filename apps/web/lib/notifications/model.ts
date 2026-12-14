// Pure presentation rules for in-app notifications: the words (catalog key), the picture, where a
// tap goes, and how a read made on this phone (not yet sent) shows up in a list from the server.
//
// Low-literacy friendly: every notification has a picture as well as words, one short sentence,
// and one place to go. A child's wording is gentle — "you finished a check", never pass / fail.

import type { MessageKey } from "../i18n/messages";
import type { AppNotification, Audience, NotificationKind, NotificationList } from "./types";
import { NOTIFICATION_KINDS } from "./types";

export function isKnownKind(kind: string): kind is NotificationKind {
  return (NOTIFICATION_KINDS as readonly string[]).includes(kind);
}

// Pictures read without words. BMP symbols carry U+FE0E (text presentation) like the nav bar.
const ICONS: Record<NotificationKind, string> = {
  homework_assigned: "✎︎",
  homework_marked: "✔︎",
  homework_returned: "↺︎",
  homework_submitted: "✉︎",
  report_card_issued: "📄",
  unit_check_done: "★︎",
  exam_done: "★︎",
  grade_promoted: "🎉",
};

export function iconFor(kind: string): string {
  return isKnownKind(kind) ? ICONS[kind] : "•";
}

const LEARNER_KEYS: Record<NotificationKind, MessageKey> = {
  homework_assigned: "notifications.learner.homework_assigned",
  homework_marked: "notifications.learner.homework_marked",
  homework_returned: "notifications.learner.homework_returned",
  // A learner never receives this kind; a generic line if a server ever sends one.
  homework_submitted: "notifications.learner.other",
  report_card_issued: "notifications.learner.report_card_issued",
  unit_check_done: "notifications.learner.unit_check_done",
  exam_done: "notifications.learner.exam_done",
  grade_promoted: "notifications.learner.grade_promoted",
};

const GUARDIAN_KEYS: Record<NotificationKind, MessageKey> = {
  homework_assigned: "notifications.guardian.homework_assigned",
  homework_marked: "notifications.guardian.homework_marked",
  homework_returned: "notifications.guardian.homework_returned",
  homework_submitted: "notifications.guardian.other",
  report_card_issued: "notifications.guardian.report_card_issued",
  unit_check_done: "notifications.guardian.unit_check_done",
  exam_done: "notifications.guardian.exam_done",
  grade_promoted: "notifications.guardian.grade_promoted",
};

export function messageKey(kind: string, audience: Audience): MessageKey {
  if (!isKnownKind(kind)) return audience === "learner" ? "notifications.learner.other" : "notifications.guardian.other";
  return audience === "learner" ? LEARNER_KEYS[kind] : GUARDIAN_KEYS[kind];
}

/** The one place a tap goes (null: nowhere useful). Learner routes are their own screens. */
export function hrefFor(n: AppNotification, audience: Audience): string | null {
  if (!isKnownKind(n.kind)) return null;
  if (audience === "learner") {
    switch (n.kind) {
      case "homework_assigned":
      case "homework_marked":
      case "homework_returned":
        return "/student/homework";
      case "report_card_issued":
        return "/student/report-cards";
      case "exam_done":
        return "/student/exams";
      case "unit_check_done":
      case "grade_promoted":
        return "/student/progress";
      default:
        return null;
    }
  }
  const ref = n.student_ref;
  if (!ref) return null;
  const child = `/guardian/children/${encodeURIComponent(ref)}`;
  return n.kind === "report_card_issued" ? `${child}/report-cards` : child;
}

/** Reads made on this phone but not yet confirmed by the server show as read (and not counted). */
export function withPendingReads(list: NotificationList, pending: ReadonlySet<string>): NotificationList {
  const notifications = list.notifications.map((n) => (!n.read && pending.has(n.id) ? { ...n, read: true } : n));
  const shown = new Set(notifications.map((n) => n.id));
  // `unread` from the server may count notifications beyond the page; adjust only by what we changed.
  const changed = list.notifications.filter((n) => !n.read && pending.has(n.id) && shown.has(n.id)).length;
  return { notifications, unread: Math.max(0, list.unread - changed) };
}

export function markLocallyRead(list: NotificationList, id: string): NotificationList {
  return withPendingReads(list, new Set([id]));
}

/** The badge text: nothing at zero, "9+" past nine (a short, countable number for a child). */
export function badgeCount(unread: number): string | null {
  if (unread <= 0) return null;
  return unread > 9 ? "9+" : String(unread);
}
