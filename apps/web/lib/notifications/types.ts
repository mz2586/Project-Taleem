// Wire types for the in-app notifications API (packages/contracts/notifications.openapi.yaml).
//
// A notification is a `kind` plus a few allowlisted references (`params`) — never a message body.
// The words come from the i18n catalog (`notifications.*`), in the reader's language.

export const NOTIFICATION_KINDS = [
  "homework_assigned",
  "homework_marked",
  "homework_returned",
  "homework_submitted",
  "report_card_issued",
  "unit_check_done",
  "exam_done",
  "grade_promoted",
] as const;

export type NotificationKind = (typeof NOTIFICATION_KINDS)[number];

export type ParamValue = string | number | boolean | null;

export interface AppNotification {
  id: string;
  /** A known kind, or a newer server's kind this build does not know (rendered generically). */
  kind: string;
  created_at: number;
  read: boolean;
  /** Guardian and teacher copies only: the learner it is about. */
  student_ref?: string;
  params: Record<string, ParamValue>;
}

export interface NotificationList {
  notifications: AppNotification[];
  unread: number;
}

/** Who is reading: shapes the wording (a child's copy is the gentlest). */
export type Audience = "learner" | "guardian";
