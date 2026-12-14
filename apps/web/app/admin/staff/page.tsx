"use client";
// Staff accounts: list, provision (Curriculum Studio roles), suspend and reinstate, through the
// existing /v1/identity/staff routes. Safeguarding lead and administrator accounts are listed but
// managed by the system operator only — the server refuses them for a platform admin as well.
import { useCallback, useEffect, useId, useState, type FormEvent } from "react";

import { FormNotice, TextField } from "@/components/form";
import { Button } from "@/design-system/Button";
import { adminApi } from "@/lib/admin/api";
import {
  ADMIN_MANAGED_ROLES,
  adminErrorKey,
  adminMayManage,
  formatWhen,
  staffStatusKey,
  type AdminManagedRole,
  type StaffWire,
} from "@/lib/admin/console";
import type { MessageKey } from "@/lib/i18n/messages";
import { useLocale } from "@/lib/i18n/useLocale";

const cell = { padding: "var(--space-2)", borderBottom: "1px solid var(--color-focus-ring)", textAlign: "start" } as const;

const roleKey = (role: string) => `admin.staff.roles.${role}` as MessageKey;

function ProvisionForm({ onCreated }: { onCreated: (staff: StaffWire) => void }) {
  const { t } = useLocale();
  const emailId = useId();
  const nameId = useId();
  const passId = useId();
  const roleId = useId();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [role, setRole] = useState<AdminManagedRole>("subject_author");
  const [error, setError] = useState<MessageKey | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const created = await adminApi.provision({ email, passphrase, displayName: name, role });
      setDone(created.display_name);
      setEmail("");
      setName("");
      setPassphrase("");
      onCreated(created);
    } catch (e) {
      setError(adminErrorKey(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby={`${roleId}-heading`} style={{ display: "grid", gap: "var(--space-3)", maxWidth: 560 }}>
      <h2 id={`${roleId}-heading`} style={{ margin: 0 }}>
        {t("admin.staff.provisionHeading")}
      </h2>
      <form onSubmit={submit} style={{ display: "grid", gap: "var(--space-3)" }}>
        <div aria-live="polite">
          {error ? (
            <p role="alert" style={{ color: "var(--color-danger)", margin: 0 }}>
              {t(error)}
            </p>
          ) : null}
          {done ? <FormNotice message={t("admin.staff.provisioned", { name: done })} /> : null}
        </div>
        <TextField id={emailId} label={t("admin.staff.email")} type="email" dir="ltr" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <TextField id={nameId} label={t("admin.staff.displayName")} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} required />
        <TextField
          id={passId}
          label={t("admin.staff.passphrase")}
          type="password"
          autoComplete="new-password"
          minLength={10}
          value={passphrase}
          onChange={(e) => setPassphrase(e.target.value)}
          required
        />
        <div style={{ display: "grid", gap: "var(--space-1)" }}>
          <label htmlFor={roleId}>{t("admin.staff.role")}</label>
          <select id={roleId} value={role} onChange={(e) => setRole(e.target.value as AdminManagedRole)} style={{ minHeight: "var(--size-touch-min)" }}>
            {ADMIN_MANAGED_ROLES.map((r) => (
              <option key={r} value={r}>
                {t(roleKey(r))}
              </option>
            ))}
          </select>
        </div>
        <div>
          <Button type="submit" variant="brand" label={t("admin.staff.provision")} loading={busy} />
        </div>
      </form>
    </section>
  );
}

export default function AdminStaffPage() {
  const { t, locale } = useLocale();
  const [staff, setStaff] = useState<StaffWire[] | null>(null);
  const [error, setError] = useState<MessageKey | null>(null);
  const [busyRef, setBusyRef] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setStaff((await adminApi.staff()).staff);
    } catch (e) {
      setError(adminErrorKey(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const replace = (updated: StaffWire) =>
    setStaff((current) => (current ?? []).map((s) => (s.staff_ref === updated.staff_ref ? updated : s)));

  async function act(member: StaffWire, suspend: boolean) {
    if (suspend && !window.confirm(t("admin.staff.confirmSuspend", { name: member.display_name }))) return;
    setBusyRef(member.staff_ref);
    setError(null);
    try {
      replace(suspend ? await adminApi.suspend(member.staff_ref) : await adminApi.reinstate(member.staff_ref));
    } catch (e) {
      setError(adminErrorKey(e));
    } finally {
      setBusyRef(null);
    }
  }

  return (
    <main style={{ display: "grid", gap: "var(--space-4)" }}>
      <h1 style={{ margin: 0 }}>{t("admin.staff.heading")}</h1>
      <p style={{ margin: 0 }}>{t("admin.staff.explain")}</p>
      <div aria-live="polite">
        {error ? (
          <p role="alert" style={{ color: "var(--color-danger)", margin: 0 }}>
            {t(error)}
          </p>
        ) : null}
        {!staff && !error ? (
          <p role="status" aria-busy="true">
            {t("common.loading")}
          </p>
        ) : null}
      </div>
      {staff && staff.length === 0 ? <p style={{ margin: 0 }}>{t("admin.staff.empty")}</p> : null}
      {staff && staff.length > 0 ? (
        <div style={{ overflowX: "auto" }}>
          <table style={{ borderCollapse: "collapse", width: "100%" }}>
            <caption className="visually-hidden">{t("admin.staff.heading")}</caption>
            <thead>
              <tr>
                <th scope="col" style={cell}>{t("admin.staff.columns.name")}</th>
                <th scope="col" style={cell}>{t("admin.staff.columns.email")}</th>
                <th scope="col" style={cell}>{t("admin.staff.columns.role")}</th>
                <th scope="col" style={cell}>{t("admin.staff.columns.status")}</th>
                <th scope="col" style={cell}>{t("admin.staff.columns.created")}</th>
                <th scope="col" style={cell}>{t("admin.staff.columns.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {staff.map((member) => (
                <tr key={member.staff_ref}>
                  <th scope="row" style={cell}>{member.display_name}</th>
                  <td style={cell} dir="ltr">{member.email}</td>
                  <td style={cell}>{t(roleKey(member.role))}</td>
                  <td style={{ ...cell, fontWeight: member.status === "active" ? 400 : 700 }}>{t(staffStatusKey(member.status))}</td>
                  <td style={cell}>{formatWhen(member.created_at, locale)}</td>
                  <td style={cell}>
                    {!adminMayManage(member.role) ? (
                      t("admin.staff.systemOnly")
                    ) : member.status === "active" ? (
                      <Button
                        variant="ghost"
                        label={t("admin.staff.suspend", { name: member.display_name })}
                        loading={busyRef === member.staff_ref}
                        onClick={() => void act(member, true)}
                      />
                    ) : (
                      <Button
                        variant="ghost"
                        label={t("admin.staff.reinstate", { name: member.display_name })}
                        loading={busyRef === member.staff_ref}
                        onClick={() => void act(member, false)}
                      />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <ProvisionForm onCreated={(created) => setStaff((current) => [...(current ?? []), created])} />
    </main>
  );
}
