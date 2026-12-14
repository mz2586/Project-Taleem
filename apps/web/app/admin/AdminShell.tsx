"use client";
// Operations console chrome: interface-locale direction, the signed-in platform admin, section
// navigation, the standing "never shows a concern" notice, and the sign-in gate (operator-
// provisioned staff account with role platform_admin, via /v1/identity/staff:signin).
import Link from "next/link";
import { useId, useState, type FormEvent, type ReactNode } from "react";

import { FormError, TextField } from "@/components/form";
import { Button } from "@/design-system/Button";
import { signInAdmin, signOutAdmin } from "@/lib/admin/session";
import { useAdminActor } from "@/lib/admin/useAdminActor";
import { identityErrorKey } from "@/lib/guardian/errors";
import type { MessageKey } from "@/lib/i18n/messages";
import { useLocale } from "@/lib/i18n/useLocale";

function AdminSignInForm() {
  const { t } = useLocale();
  const emailId = useId();
  const passphraseId = useId();
  const [email, setEmail] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [error, setError] = useState<MessageKey | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await signInAdmin(email, passphrase);
      if (!result.ok) {
        setError(result.reason === "not-admin" ? "admin.console.notAdmin" : "auth.errors.generic");
        return;
      }
      setPassphrase("");
    } catch (e) {
      setError(identityErrorKey(e, "guardian-sign-in"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ maxWidth: 560, display: "grid", gap: "var(--space-4)" }}>
      <h1 style={{ margin: 0 }}>{t("admin.console.signInHeading")}</h1>
      <form onSubmit={submit} style={{ display: "grid", gap: "var(--space-3)" }}>
        <div aria-live="polite">{error ? <FormError message={t(error)} /> : null}</div>
        <TextField
          id={emailId}
          label={t("auth.guardianSignIn.email")}
          type="email"
          dir="ltr"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="username"
          required
        />
        <TextField
          id={passphraseId}
          label={t("auth.guardianSignIn.passphrase")}
          type="password"
          value={passphrase}
          onChange={(e) => setPassphrase(e.target.value)}
          autoComplete="current-password"
          required
        />
        <Button type="submit" variant="brand" label={t("admin.console.signIn")} loading={busy} />
      </form>
    </main>
  );
}

const NAV: Array<{ href: string; key: MessageKey }> = [
  { href: "/admin", key: "admin.console.nav.overview" },
  { href: "/admin/staff", key: "admin.console.nav.staff" },
  { href: "/admin/on-call", key: "admin.console.nav.onCall" },
  { href: "/admin/audit", key: "admin.console.nav.audit" },
];

const navLink = {
  display: "inline-flex",
  minHeight: "var(--size-touch-min)",
  alignItems: "center",
  color: "var(--color-action-primary)",
} as const;

export function AdminShell({ children }: { children: ReactNode }) {
  const { t, dir, locale } = useLocale();
  const session = useAdminActor();

  return (
    <div lang={locale} dir={dir} style={{ padding: "var(--space-6) var(--space-4)", maxWidth: 1100, margin: "0 auto" }}>
      <a href="#admin-main" className="skip-link">
        {t("common.skipToContent")}
      </a>
      <header
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: "var(--space-3)",
          alignItems: "center",
          justifyContent: "space-between",
          borderBottom: "1px solid var(--color-focus-ring)",
          paddingBottom: "var(--space-3)",
          marginBottom: "var(--space-4)",
        }}
      >
        <p style={{ margin: 0 }}>
          <strong style={{ color: "var(--color-brand)" }}>{t("admin.console.title")}</strong>
          <span style={{ marginInlineStart: "var(--space-2)" }}>{t("admin.console.tagline")}</span>
        </p>
        {session.status === "signed-in" ? (
          <div style={{ display: "flex", gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
            <span>{t("admin.console.signedInAs", { subject: session.actor.subject })}</span>
            <Button variant="ghost" label={t("admin.console.signOut")} onClick={() => void signOutAdmin()} />
          </div>
        ) : null}
      </header>
      {session.status === "signed-in" ? (
        <nav aria-label={t("admin.console.nav.label")} style={{ marginBottom: "var(--space-4)" }}>
          <ul style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-4)", listStyle: "none", margin: 0, padding: 0 }}>
            {NAV.map((item) => (
              <li key={item.href}>
                <Link href={item.href} style={navLink}>
                  {t(item.key)}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      ) : null}
      <p
        style={{ margin: "0 0 var(--space-4)", padding: "var(--space-3)", border: "1px solid var(--color-focus-ring)", borderRadius: "var(--radius-md)" }}
      >
        {t("admin.console.notice")}
      </p>
      <div id="admin-main" tabIndex={-1}>
        {session.status === "loading" ? (
          <p role="status" aria-busy="true">
            {t("common.loading")}
          </p>
        ) : session.status === "signed-out" ? (
          <AdminSignInForm />
        ) : (
          children
        )}
      </div>
    </div>
  );
}
