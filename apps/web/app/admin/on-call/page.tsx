"use client";
// Safeguarding on-call: who is on call now and next, coverage, the roster (add / cancel shifts),
// and the queue as on-call sees it — counts, ages, escalation and overdue state only. The server
// sends no concern id, learner ref, category or text here; leads open concerns in /safeguarding.
import { useCallback, useEffect, useId, useState, type FormEvent } from "react";

import { Button } from "@/design-system/Button";
import { adminApi } from "@/lib/admin/api";
import {
  adminErrorKey,
  coverageKey,
  coverageState,
  formatWhen,
  shiftWindow,
  type OnCallWire,
  type ShiftWire,
  type StaffWire,
} from "@/lib/admin/console";
import type { MessageKey } from "@/lib/i18n/messages";
import { useLocale } from "@/lib/i18n/useLocale";
import { ageLabel, overdueKey, statusKey } from "@/lib/safeguarding/triage";

const cell = { padding: "var(--space-2)", borderBottom: "1px solid var(--color-focus-ring)", textAlign: "start" } as const;

function ShiftTable({
  shifts,
  caption,
  onCancel,
  busyId,
}: {
  shifts: ShiftWire[];
  caption: string;
  onCancel: (shift: ShiftWire) => void;
  busyId: string | null;
}) {
  const { t, locale } = useLocale();
  if (shifts.length === 0) return <p style={{ margin: 0 }}>{t("admin.onCall.none")}</p>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ borderCollapse: "collapse", width: "100%" }}>
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" style={cell}>{t("admin.onCall.columns.lead")}</th>
            <th scope="col" style={cell}>{t("admin.onCall.columns.tier")}</th>
            <th scope="col" style={cell}>{t("admin.onCall.columns.starts")}</th>
            <th scope="col" style={cell}>{t("admin.onCall.columns.ends")}</th>
            <th scope="col" style={cell}>{t("admin.onCall.columns.state")}</th>
            <th scope="col" style={cell}>{t("admin.onCall.columns.actions")}</th>
          </tr>
        </thead>
        <tbody>
          {shifts.map((s) => {
            const name = s.display_name ?? s.staff_ref;
            return (
              <tr key={s.shift_id}>
                <th scope="row" style={cell}>{name}</th>
                <td style={cell}>{t(`admin.onCall.tier.${s.tier}` as MessageKey)}</td>
                <td style={cell}>{formatWhen(s.starts_at, locale)}</td>
                <td style={cell}>{formatWhen(s.ends_at, locale)}</td>
                <td style={{ ...cell, fontWeight: s.lead_active ? 400 : 700, color: s.lead_active ? undefined : "var(--color-danger)" }}>
                  {t(s.lead_active ? "admin.onCall.leadActive" : "admin.onCall.leadInactive")}
                </td>
                <td style={cell}>
                  <Button
                    variant="ghost"
                    label={t("admin.onCall.cancel", { name })}
                    loading={busyId === s.shift_id}
                    onClick={() => onCancel(s)}
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function AddShiftForm({ leads, onAdded }: { leads: StaffWire[]; onAdded: () => void }) {
  const { t } = useLocale();
  const baseId = useId();
  const [staffRef, setStaffRef] = useState("");
  const [tier, setTier] = useState<"primary" | "backup">("primary");
  const [starts, setStarts] = useState("");
  const [ends, setEnds] = useState("");
  const [error, setError] = useState<MessageKey | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const chosen = staffRef || leads[0]?.staff_ref || "";

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setDone(false);
    const window_ = shiftWindow(starts, ends);
    if (typeof window_ === "string") {
      setError(window_);
      return;
    }
    setBusy(true);
    try {
      await adminApi.addShift({ staffRef: chosen, tier, ...window_ });
      setDone(true);
      setStarts("");
      setEnds("");
      onAdded();
    } catch (e) {
      setError(adminErrorKey(e));
    } finally {
      setBusy(false);
    }
  }

  const field = { display: "grid", gap: "var(--space-1)" } as const;
  const control = { minHeight: "var(--size-touch-min)" } as const;

  return (
    <section aria-labelledby={`${baseId}-h`} style={{ display: "grid", gap: "var(--space-3)", maxWidth: 560 }}>
      <h2 id={`${baseId}-h`} style={{ margin: 0 }}>
        {t("admin.onCall.addHeading")}
      </h2>
      {leads.length === 0 ? (
        <p style={{ margin: 0 }}>{t("admin.onCall.leadNone")}</p>
      ) : (
        <form onSubmit={submit} style={{ display: "grid", gap: "var(--space-3)" }}>
          <div aria-live="polite">
            {error ? (
              <p role="alert" style={{ color: "var(--color-danger)", margin: 0 }}>
                {t(error)}
              </p>
            ) : null}
            {done ? <p style={{ margin: 0 }}>{t("admin.onCall.added")}</p> : null}
          </div>
          <div style={field}>
            <label htmlFor={`${baseId}-lead`}>{t("admin.onCall.leadLabel")}</label>
            <select id={`${baseId}-lead`} value={chosen} onChange={(e) => setStaffRef(e.target.value)} style={control}>
              {leads.map((l) => (
                <option key={l.staff_ref} value={l.staff_ref}>
                  {l.display_name}
                </option>
              ))}
            </select>
          </div>
          <div style={field}>
            <label htmlFor={`${baseId}-tier`}>{t("admin.onCall.tierLabel")}</label>
            <select id={`${baseId}-tier`} value={tier} onChange={(e) => setTier(e.target.value as "primary" | "backup")} style={control}>
              <option value="primary">{t("admin.onCall.tier.primary")}</option>
              <option value="backup">{t("admin.onCall.tier.backup")}</option>
            </select>
          </div>
          <div style={field}>
            <label htmlFor={`${baseId}-starts`}>{t("admin.onCall.startsLabel")}</label>
            <input id={`${baseId}-starts`} type="datetime-local" value={starts} onChange={(e) => setStarts(e.target.value)} style={control} required />
          </div>
          <div style={field}>
            <label htmlFor={`${baseId}-ends`}>{t("admin.onCall.endsLabel")}</label>
            <input id={`${baseId}-ends`} type="datetime-local" value={ends} onChange={(e) => setEnds(e.target.value)} style={control} required />
          </div>
          <div>
            <Button type="submit" variant="brand" label={t("admin.onCall.add")} loading={busy} />
          </div>
        </form>
      )}
    </section>
  );
}

export default function AdminOnCallPage() {
  const { t } = useLocale();
  const [view, setView] = useState<OnCallWire | null>(null);
  const [leads, setLeads] = useState<StaffWire[]>([]);
  const [error, setError] = useState<MessageKey | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [onCall, staff] = await Promise.all([adminApi.onCall(), adminApi.staff()]);
      setView(onCall);
      setLeads(staff.staff.filter((s) => s.role === "safeguarding_lead" && s.status === "active"));
    } catch (e) {
      setError(adminErrorKey(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function cancel(shift: ShiftWire) {
    if (!window.confirm(t("admin.onCall.confirmCancel"))) return;
    setBusyId(shift.shift_id);
    setError(null);
    try {
      await adminApi.cancelShift(shift.shift_id);
      await load();
    } catch (e) {
      setError(adminErrorKey(e));
    } finally {
      setBusyId(null);
    }
  }

  const queue = view?.queue;
  const oldest = queue?.oldest_unacknowledged_age_seconds ?? null;
  const oldestAge = oldest === null ? null : ageLabel(oldest);
  const coverage = view ? coverageState(view.coverage) : null;

  return (
    <main style={{ display: "grid", gap: "var(--space-4)" }}>
      <h1 style={{ margin: 0 }}>{t("admin.onCall.heading")}</h1>
      <p style={{ margin: 0 }}>{t("admin.onCall.explain")}</p>
      <div aria-live="polite">
        {error ? (
          <p role="alert" style={{ color: "var(--color-danger)", margin: 0 }}>
            {t(error)}
          </p>
        ) : null}
        {!view && !error ? (
          <p role="status" aria-busy="true">
            {t("common.loading")}
          </p>
        ) : null}
      </div>

      {view && coverage ? (
        <>
          <p
            style={{
              margin: 0,
              padding: "var(--space-3)",
              fontWeight: 700,
              border: `2px solid ${coverage === "covered" ? "var(--color-focus-ring)" : "var(--color-danger)"}`,
              borderRadius: "var(--radius-md)",
            }}
          >
            {t(coverageKey(coverage))}
          </p>

          <section style={{ display: "grid", gap: "var(--space-2)" }}>
            <h2 style={{ margin: 0 }}>{t("admin.onCall.nowHeading")}</h2>
            <ShiftTable shifts={view.on_call} caption={t("admin.onCall.nowHeading")} onCancel={(s) => void cancel(s)} busyId={busyId} />
          </section>
          <section style={{ display: "grid", gap: "var(--space-2)" }}>
            <h2 style={{ margin: 0 }}>{t("admin.onCall.upcomingHeading")}</h2>
            <ShiftTable shifts={view.upcoming} caption={t("admin.onCall.upcomingHeading")} onCancel={(s) => void cancel(s)} busyId={busyId} />
          </section>
        </>
      ) : null}

      {queue ? (
        <section style={{ display: "grid", gap: "var(--space-2)" }}>
          <h2 style={{ margin: 0 }}>{t("admin.onCall.queueHeading")}</h2>
          <ul style={{ margin: 0 }}>
            <li>{t("admin.onCall.open", { n: queue.open_total })}</li>
            <li>{t("admin.onCall.unacknowledged", { n: queue.unacknowledged_total })}</li>
            <li>{t("admin.onCall.escalated", { n: queue.escalated_total })}</li>
            <li>{t("admin.onCall.overdue", { n: queue.overdue_total })}</li>
            <li>
              {oldestAge
                ? t("admin.onCall.oldest", { age: t(oldestAge.key, oldestAge.params) })
                : t("admin.onCall.oldestNone")}
            </li>
          </ul>
          <h3 style={{ margin: 0 }}>{t("admin.onCall.byPriority")}</h3>
          <ul style={{ margin: 0 }}>
            {(["T1", "T2", "T3"] as const).map((p) => (
              <li key={p}>
                {t("admin.onCall.priorityRow", {
                  priority: p,
                  open: queue.by_priority[p]?.open ?? 0,
                  unacknowledged: queue.by_priority[p]?.unacknowledged ?? 0,
                })}
              </li>
            ))}
          </ul>
          {queue.items.length > 0 ? (
            <div style={{ overflowX: "auto" }}>
              <table style={{ borderCollapse: "collapse", width: "100%" }}>
                <caption style={{ textAlign: "start", fontWeight: 700 }}>{t("admin.onCall.itemsHeading")}</caption>
                <thead>
                  <tr>
                    <th scope="col" style={cell}>{t("admin.onCall.itemColumns.priority")}</th>
                    <th scope="col" style={cell}>{t("admin.onCall.itemColumns.status")}</th>
                    <th scope="col" style={cell}>{t("admin.onCall.itemColumns.age")}</th>
                    <th scope="col" style={cell}>{t("admin.onCall.itemColumns.overdue")}</th>
                    <th scope="col" style={cell}>{t("admin.onCall.itemColumns.escalated")}</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.items.map((item, index) => {
                    const age = ageLabel(item.age_seconds);
                    return (
                      <tr key={index}>
                        <td style={{ ...cell, fontWeight: item.priority === "T1" ? 700 : 400 }}>{item.priority}</td>
                        <td style={cell}>{t(statusKey(item.status))}</td>
                        <td style={cell}>{t(age.key, age.params)}</td>
                        <td style={{ ...cell, fontWeight: item.overdue ? 700 : 400 }}>{t(overdueKey(item.overdue))}</td>
                        <td style={cell}>{t(item.escalated ? "admin.onCall.yes" : "admin.onCall.no")}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : null}

      {view ? <AddShiftForm leads={leads} onAdded={() => void load()} /> : null}
    </main>
  );
}
