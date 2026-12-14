"use client";
// Operations console overview: the kill switch (existing /v1/ops control) and links to the other
// sections. Engaging asks for a reason, which the server records with the state change.
import { useCallback, useEffect, useId, useState } from "react";

import { TextField } from "@/components/form";
import { Button } from "@/design-system/Button";
import { adminApi } from "@/lib/admin/api";
import { adminErrorKey, formatWhen, type KillSwitchWire } from "@/lib/admin/console";
import type { MessageKey } from "@/lib/i18n/messages";
import { useLocale } from "@/lib/i18n/useLocale";

export default function AdminOverviewPage() {
  const { t, locale } = useLocale();
  const reasonId = useId();
  const [state, setState] = useState<KillSwitchWire | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<MessageKey | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setState(await adminApi.killSwitch());
    } catch (e) {
      setError(adminErrorKey(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function toggle(engage: boolean) {
    if (!window.confirm(t(engage ? "admin.killSwitch.confirmEngage" : "admin.killSwitch.confirmDisengage"))) return;
    setBusy(true);
    setError(null);
    try {
      setState(engage ? await adminApi.engage(reason.trim() || "operator-engaged") : await adminApi.disengage());
      setReason("");
    } catch (e) {
      setError(adminErrorKey(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ display: "grid", gap: "var(--space-4)" }}>
      <h1 style={{ margin: 0 }}>{t("admin.killSwitch.heading")}</h1>
      <p style={{ margin: 0 }}>{t("admin.killSwitch.explain")}</p>
      <div aria-live="polite">
        {error ? (
          <p role="alert" style={{ color: "var(--color-danger)", margin: 0 }}>
            {t(error)}
          </p>
        ) : null}
        {!state && !error ? (
          <p role="status" aria-busy="true">
            {t("common.loading")}
          </p>
        ) : null}
      </div>
      {state ? (
        <section
          aria-label={t("admin.killSwitch.heading")}
          style={{
            display: "grid",
            gap: "var(--space-2)",
            padding: "var(--space-3)",
            border: `2px solid ${state.engaged ? "var(--color-danger)" : "var(--color-focus-ring)"}`,
            borderRadius: "var(--radius-md)",
          }}
        >
          <strong>{t(state.engaged ? "admin.killSwitch.engaged" : "admin.killSwitch.disengaged")}</strong>
          {state.engaged && state.reason ? <span>{t("admin.killSwitch.reason", { reason: state.reason })}</span> : null}
          {state.changed_at > 0 ? (
            <span>{t("admin.killSwitch.changedAt", { when: formatWhen(state.changed_at, locale) })}</span>
          ) : null}
          {state.engaged ? (
            <div>
              <Button variant="primary" label={t("admin.killSwitch.disengage")} loading={busy} onClick={() => void toggle(false)} />
            </div>
          ) : (
            <div style={{ display: "grid", gap: "var(--space-2)", maxWidth: 480 }}>
              <TextField
                id={reasonId}
                label={t("admin.killSwitch.reasonLabel")}
                value={reason}
                maxLength={200}
                onChange={(e) => setReason(e.target.value)}
              />
              <div>
                <Button variant="danger" label={t("admin.killSwitch.engage")} loading={busy} onClick={() => void toggle(true)} />
              </div>
            </div>
          )}
        </section>
      ) : null}
    </main>
  );
}
