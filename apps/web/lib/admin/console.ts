// View-model for the operations console. Pure; unit-tested.
//
// The server decides who may see and do what (PDP + live staff-account gate); these functions only
// shape requests and arrange what it returned: audit filter query strings, datetime-local <-> epoch
// seconds, which staff roles the admin may manage, and the on-call coverage summary.

import type { Locale } from "../i18n/config";
import { intlLocale } from "../i18n/format";
import type { MessageKey } from "../i18n/messages";
import type { Priority } from "../safeguarding/categories";
import type { SlaWire } from "../safeguarding/triage";

export type StaffStatus = "active" | "locked" | "suspended";

export interface StaffWire {
  staff_ref: string;
  email: string;
  display_name: string;
  role: string;
  status: StaffStatus;
  created_at: number;
}

export interface KillSwitchWire {
  engaged: boolean;
  reason: string;
  changed_at: number;
}

export interface AuditEventWire {
  event_id: string;
  at: number;
  action: string;
  actor_ref: string;
  actor_role: string;
  subject_ref: string;
  correlation_id: string;
  detail: Record<string, unknown>;
}

export interface AuditPageWire {
  events: AuditEventWire[];
  next_cursor: string | null;
}

export interface ShiftWire {
  shift_id: string;
  staff_ref: string;
  display_name: string | null;
  lead_active: boolean;
  tier: "primary" | "backup";
  starts_at: number;
  ends_at: number;
  created_by: string;
  created_at: number;
  cancelled_at: number | null;
}

export interface OnCallItemWire {
  priority: Priority;
  status: "open" | "acknowledged" | "escalated";
  age_seconds: number;
  overdue: boolean | null;
  acknowledged: boolean;
  escalated: boolean;
}

export interface OnCallQueueWire {
  generated_at: number;
  sla: SlaWire;
  open_total: number;
  unacknowledged_total: number;
  escalated_total: number;
  overdue_total: number;
  oldest_unacknowledged_age_seconds: number | null;
  by_priority: Record<Priority, { open: number; unacknowledged: number }>;
  items: OnCallItemWire[];
}

export interface OnCallWire {
  generated_at: number;
  on_call: ShiftWire[];
  upcoming: ShiftWire[];
  coverage: { primary: boolean; backup: boolean };
  queue: OnCallQueueWire;
}

/** Roles a platform admin may provision, suspend and reinstate (the server enforces the same). */
export const ADMIN_MANAGED_ROLES = [
  "subject_author",
  "subject_expert",
  "instructional_designer",
  "a11y_specialist",
  "language_editor",
  "safety_officer",
  "curriculum_architect",
] as const;
export type AdminManagedRole = (typeof ADMIN_MANAGED_ROLES)[number];

export function adminMayManage(role: string): boolean {
  return (ADMIN_MANAGED_ROLES as readonly string[]).includes(role);
}

export interface AuditFilters {
  actor: string;
  action: string;
  subject: string;
  /** `datetime-local` values (local time) or "". */
  from: string;
  to: string;
}

export const EMPTY_FILTERS: AuditFilters = { actor: "", action: "", subject: "", from: "", to: "" };

/** `datetime-local` value -> epoch seconds; null when empty or unparseable. */
export function localToEpoch(value: string): number | null {
  if (!value.trim()) return null;
  const ms = new Date(value).getTime();
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
}

/** Epoch seconds -> `datetime-local` value (local time, minute precision). */
export function epochToLocal(seconds: number): string {
  const d = new Date(seconds * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** The `/v1/ops/audit` query string for these filters (empty filters are left out). */
export function auditQuery(filters: AuditFilters, cursor: string | null, limit = 50): string {
  const params = new URLSearchParams();
  for (const key of ["actor", "action", "subject"] as const) {
    const value = filters[key].trim();
    if (value) params.set(key, value);
  }
  const from = localToEpoch(filters.from);
  const to = localToEpoch(filters.to);
  if (from !== null) params.set("from", String(from));
  // "to" is inclusive to the end of the chosen minute.
  if (to !== null) params.set("to", String(to + 59));
  if (cursor) params.set("cursor", cursor);
  params.set("limit", String(limit));
  return params.toString();
}

/** Local filter check before a request: "from" after "to" is refused here and by the server. */
export function filterError(filters: AuditFilters): MessageKey | null {
  const from = localToEpoch(filters.from);
  const to = localToEpoch(filters.to);
  if (from !== null && to !== null && from > to) return "admin.audit.rangeError";
  return null;
}

/** Compact, stable rendering of an entry's detail (refs and counts only, by the server's design). */
export function detailText(detail: Record<string, unknown>): string {
  const keys = Object.keys(detail).sort();
  if (keys.length === 0) return "";
  return keys.map((k) => `${k}=${JSON.stringify(detail[k])}`).join(", ");
}

export type CoverageState = "covered" | "backupOnly" | "uncovered";

export function coverageState(coverage: OnCallWire["coverage"]): CoverageState {
  if (coverage.primary) return "covered";
  return coverage.backup ? "backupOnly" : "uncovered";
}

export function coverageKey(state: CoverageState): MessageKey {
  return `admin.onCall.coverage.${state}` as MessageKey;
}

export function staffStatusKey(status: StaffStatus): MessageKey {
  return `admin.staff.status.${status}` as MessageKey;
}

/** Shift input from two `datetime-local` values; a message key when they cannot make a shift. */
export function shiftWindow(startsLocal: string, endsLocal: string): { startsAt: number; endsAt: number } | MessageKey {
  const startsAt = localToEpoch(startsLocal);
  const endsAt = localToEpoch(endsLocal);
  if (startsAt === null || endsAt === null) return "admin.onCall.windowRequired";
  if (endsAt <= startsAt) return "admin.onCall.windowOrder";
  return { startsAt, endsAt };
}

/** Error copy for an admin action. 403 STAFF_INACTIVE means this admin's own account stopped. */
export function adminErrorKey(error: unknown): MessageKey {
  const status = (error as { status?: unknown } | null)?.status;
  const code = (error as { problem?: { code?: unknown } } | null)?.problem?.code;
  if (status === 0) return "admin.errors.offline";
  if (status === 403 && code === "STAFF_INACTIVE") return "admin.errors.inactive";
  if (status === 403) return "admin.errors.denied";
  if (status === 404) return "admin.errors.notFound";
  if (status === 409) return "admin.errors.conflict";
  if (status === 422) return "admin.errors.invalid";
  return "admin.errors.generic";
}

/** Epoch seconds as a local date and time in the interface locale (Western digits). */
export function formatWhen(seconds: number, locale: Locale): string {
  const date = new Date(seconds * 1000);
  try {
    return new Intl.DateTimeFormat(intlLocale(locale), { dateStyle: "medium", timeStyle: "short" }).format(date);
  } catch {
    return date.toISOString();
  }
}
