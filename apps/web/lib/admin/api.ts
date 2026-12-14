// Typed client for the operations console (platform_admin token from ./session).
//
// Staff accounts: /v1/identity/staff (identity.openapi.yaml). Kill switch, audit review and the
// safeguarding on-call roster: /v1/ops (ops.openapi.yaml). Nothing here reads a concern, a learner
// or a child's words: the on-call queue overview is anonymised by the server.

import { createApiClient } from "../apiClient";
import { API_BASE } from "../session/config";
import { ApiError } from "../student/types";
import {
  auditQuery,
  type AdminManagedRole,
  type AuditFilters,
  type AuditPageWire,
  type KillSwitchWire,
  type OnCallWire,
  type ShiftWire,
  type StaffWire,
} from "./console";
import { adminSession, refreshAdmin } from "./session";

const admin = createApiClient(API_BASE, () => adminSession.token() ?? "");

/** One retry after a refresh on 401 (the access token lives an hour); then the error surfaces. */
async function asAdmin<T>(call: () => Promise<T>): Promise<T> {
  try {
    return await call();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401 && (await refreshAdmin())) return call();
    throw error;
  }
}

const staffPath = (ref: string) => `/v1/identity/staff/${encodeURIComponent(ref)}`;

export const adminApi = {
  staff: () => asAdmin(() => admin.get<{ staff: StaffWire[] }>("/v1/identity/staff")),
  provision: (body: { email: string; passphrase: string; displayName: string; role: AdminManagedRole }) =>
    asAdmin(() => admin.post<StaffWire>("/v1/identity/staff", body)),
  suspend: (ref: string) => asAdmin(() => admin.post<StaffWire>(`${staffPath(ref)}:suspend`)),
  reinstate: (ref: string) => asAdmin(() => admin.post<StaffWire>(`${staffPath(ref)}:reinstate`)),

  killSwitch: () => asAdmin(() => admin.get<KillSwitchWire>("/v1/ops/kill-switch")),
  engage: (reason: string) => asAdmin(() => admin.post<KillSwitchWire>("/v1/ops/kill-switch:engage", { reason })),
  disengage: () => asAdmin(() => admin.post<KillSwitchWire>("/v1/ops/kill-switch:disengage")),

  onCall: () => asAdmin(() => admin.get<OnCallWire>("/v1/ops/on-call")),
  addShift: (body: { staffRef: string; tier: "primary" | "backup"; startsAt: number; endsAt: number }) =>
    asAdmin(() => admin.post<ShiftWire>("/v1/ops/on-call/shifts", body)),
  cancelShift: (shiftId: string) =>
    asAdmin(() => admin.post<ShiftWire>(`/v1/ops/on-call/shifts/${encodeURIComponent(shiftId)}:cancel`)),

  /** Every page served is an audited read (`ops.audit_viewed`). */
  audit: (filters: AuditFilters, cursor: string | null) =>
    asAdmin(() => admin.get<AuditPageWire>(`/v1/ops/audit?${auditQuery(filters, cursor)}`)),
  auditActions: () => asAdmin(() => admin.get<{ actions: string[] }>("/v1/ops/audit/actions")),
};
