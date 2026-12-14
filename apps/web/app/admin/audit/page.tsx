"use client";
// Audit log review: filter by actor, action, subject and time; newest first; "show older" pages
// with the server's keyset cursor. Read-only — there is no edit or delete anywhere — and every
// search is itself recorded by the server as an `ops.audit_viewed` entry.
import { useCallback, useEffect, useId, useState, type FormEvent } from "react";

import { TextField } from "@/components/form";
import { Button } from "@/design-system/Button";
import { adminApi } from "@/lib/admin/api";
import {
  EMPTY_FILTERS,
  adminErrorKey,
  detailText,
  filterError,
  formatWhen,
  type AuditEventWire,
  type AuditFilters,
} from "@/lib/admin/console";
import type { MessageKey } from "@/lib/i18n/messages";
import { useLocale } from "@/lib/i18n/useLocale";

const cell = { padding: "var(--space-2)", borderBottom: "1px solid var(--color-focus-ring)", textAlign: "start", verticalAlign: "top" } as const;
const mono = { ...cell, fontFamily: "var(--font-mono, monospace)", fontSize: "0.875em", wordBreak: "break-all" } as const;

export default function AdminAuditPage() {
  const { t, locale } = useLocale();
  const baseId = useId();
  const [draft, setDraft] = useState<AuditFilters>(EMPTY_FILTERS);
  const [actions, setActions] = useState<string[]>([]);
  const [events, setEvents] = useState<AuditEventWire[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [applied, setApplied] = useState<AuditFilters>(EMPTY_FILTERS);
  const [error, setError] = useState<MessageKey | null>(null);
  const [busy, setBusy] = useState(false);

  const search = useCallback(async (filters: AuditFilters, after: string | null) => {
    const invalid = filterError(filters);
    if (invalid) {
      setError(invalid);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const page = await adminApi.audit(filters, after);
      setEvents((current) => (after ? [...(current ?? []), ...page.events] : page.events));
      setCursor(page.next_cursor);
      setApplied(filters);
    } catch (e) {
      setError(adminErrorKey(e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void search(EMPTY_FILTERS, null);
    adminApi
      .auditActions()
      .then((r) => setActions(r.actions))
      .catch(() => setActions([]));
  }, [search]);

  function submit(event: FormEvent) {
    event.preventDefault();
    void search(draft, null);
  }

  function clear() {
    setDraft(EMPTY_FILTERS);
    void search(EMPTY_FILTERS, null);
  }

  const set = (key: keyof AuditFilters) => (value: string) => setDraft((d) => ({ ...d, [key]: value }));
  const field = { display: "grid", gap: "var(--space-1)" } as const;
  const control = { minHeight: "var(--size-touch-min)" } as const;

  return (
    <main style={{ display: "grid", gap: "var(--space-4)" }}>
      <h1 style={{ margin: 0 }}>{t("admin.audit.heading")}</h1>
      <p style={{ margin: 0 }}>{t("admin.audit.readOnly")}</p>

      <form
        onSubmit={submit}
        style={{ display: "grid", gap: "var(--space-3)", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", alignItems: "end" }}
      >
        <TextField id={`${baseId}-actor`} label={t("admin.audit.actor")} dir="ltr" maxLength={64} value={draft.actor} onChange={(e) => set("actor")(e.target.value)} />
        <div style={field}>
          <label htmlFor={`${baseId}-action`}>{t("admin.audit.action")}</label>
          <select id={`${baseId}-action`} value={draft.action} onChange={(e) => set("action")(e.target.value)} style={control} dir="ltr">
            <option value="">{t("admin.audit.anyAction")}</option>
            {actions.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </div>
        <TextField id={`${baseId}-subject`} label={t("admin.audit.subject")} dir="ltr" maxLength={64} value={draft.subject} onChange={(e) => set("subject")(e.target.value)} />
        <div style={field}>
          <label htmlFor={`${baseId}-from`}>{t("admin.audit.from")}</label>
          <input id={`${baseId}-from`} type="datetime-local" value={draft.from} onChange={(e) => set("from")(e.target.value)} style={control} />
        </div>
        <div style={field}>
          <label htmlFor={`${baseId}-to`}>{t("admin.audit.to")}</label>
          <input id={`${baseId}-to`} type="datetime-local" value={draft.to} onChange={(e) => set("to")(e.target.value)} style={control} />
        </div>
        <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
          <Button type="submit" variant="brand" label={t("admin.audit.search")} loading={busy} />
          <Button type="button" variant="ghost" label={t("admin.audit.clear")} onClick={clear} />
        </div>
      </form>

      <div aria-live="polite">
        {error ? (
          <p role="alert" style={{ color: "var(--color-danger)", margin: 0 }}>
            {t(error)}
          </p>
        ) : null}
        {!events && !error ? (
          <p role="status" aria-busy="true">
            {t("common.loading")}
          </p>
        ) : null}
      </div>

      {events && events.length === 0 ? <p style={{ margin: 0 }}>{t("admin.audit.empty")}</p> : null}
      {events && events.length > 0 ? (
        <div style={{ overflowX: "auto" }}>
          <table style={{ borderCollapse: "collapse", width: "100%" }}>
            <caption className="visually-hidden">{t("admin.audit.heading")}</caption>
            <thead>
              <tr>
                <th scope="col" style={cell}>{t("admin.audit.columns.at")}</th>
                <th scope="col" style={cell}>{t("admin.audit.columns.action")}</th>
                <th scope="col" style={cell}>{t("admin.audit.columns.actor")}</th>
                <th scope="col" style={cell}>{t("admin.audit.columns.role")}</th>
                <th scope="col" style={cell}>{t("admin.audit.columns.subject")}</th>
                <th scope="col" style={cell}>{t("admin.audit.columns.detail")}</th>
              </tr>
            </thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.event_id}>
                  <td style={cell}>{formatWhen(e.at, locale)}</td>
                  <td style={mono} dir="ltr">{e.action}</td>
                  <td style={mono} dir="ltr">{e.actor_ref}</td>
                  <td style={mono} dir="ltr">{e.actor_role}</td>
                  <td style={mono} dir="ltr">{e.subject_ref}</td>
                  <td style={mono} dir="ltr">{detailText(e.detail)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {events && events.length > 0 ? (
        cursor ? (
          <div>
            <Button variant="ghost" label={t("admin.audit.loadMore")} loading={busy} onClick={() => void search(applied, cursor)} />
          </div>
        ) : (
          <p style={{ margin: 0 }}>{t("admin.audit.end")}</p>
        )
      ) : null}
    </main>
  );
}
