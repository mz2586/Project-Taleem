"use client";
// The notification bell: a "Messages" button with a count, opening a short list. Each message is a
// picture and one sentence (lib/notifications/model.ts + the `notifications` catalog), one place to
// go, and "OK, seen". It shows the list saved on this phone first, then the server's; with no
// internet it says so and keeps working — a "seen" made offline is saved and sent later.
//
// Used in the learner app header (audience "learner") and the guardian portal (audience
// "guardian"). Text is always visible next to the bell picture: no icon-only controls.
import Link from "next/link";
import { useCallback, useEffect, useId, useMemo, useState } from "react";

import { buttonStyle } from "@/design-system/Button";
import { useLocale } from "@/lib/i18n/useLocale";
import type { NotificationInbox, InboxState } from "@/lib/notifications/inbox";
import { badgeCount, hrefFor, iconFor, markLocallyRead, messageKey } from "@/lib/notifications/model";
import type { AppNotification, Audience } from "@/lib/notifications/types";

type Status = "loading" | "ready" | "error";

export interface NotificationBellProps {
  audience: Audience;
  /** Built lazily in the browser (the learner inbox needs IndexedDB). Null: nobody signed in. */
  makeInbox: () => NotificationInbox | null;
  /** Guardian: a child's display name for a student_ref (falls back to "Your child"). */
  childName?: (studentRef: string | undefined) => string | null;
}

export function NotificationBell({ audience, makeInbox, childName }: NotificationBellProps) {
  const { t } = useLocale();
  const panelId = useId();
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<InboxState | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [queuedNote, setQueuedNote] = useState(false);
  const inbox = useMemo(() => (typeof window === "undefined" ? null : makeInbox()), [makeInbox]);

  const load = useCallback(async () => {
    if (!inbox) return;
    try {
      const saved = await inbox.cached();
      if (saved.fetchedAt !== null) {
        setState(saved);
        setStatus("ready");
      }
      setState(await inbox.refresh());
      setStatus("ready");
    } catch {
      setStatus((s) => (s === "ready" ? s : "error"));
    }
  }, [inbox]);

  useEffect(() => {
    void load();
    if (typeof window === "undefined") return;
    const again = () => void load();
    window.addEventListener("online", again);
    return () => window.removeEventListener("online", again);
  }, [load]);

  const seen = useCallback(
    async (n: AppNotification) => {
      if (!inbox) return;
      setState((s) => (s ? { ...s, list: markLocallyRead(s.list, n.id) } : s));
      try {
        const { queued } = await inbox.markRead(n.id);
        setQueuedNote(queued);
      } catch {
        // Not signed in any more, or no permission: the list refreshes on the next load.
      }
    },
    [inbox],
  );

  if (!inbox) return null;
  const unread = state?.list.unread ?? 0;
  const badge = badgeCount(unread);
  const words = (n: AppNotification) =>
    t(messageKey(n.kind, audience), audience === "guardian" ? { child: childName?.(n.student_ref) ?? t("notifications.childFallback") } : undefined);

  return (
    <div style={{ position: "relative" }}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        style={{ ...buttonStyle("ghost"), display: "inline-flex", alignItems: "center", gap: "var(--space-1)" }}
      >
        <span aria-hidden="true">🔔</span>
        <span>{badge ? t("notifications.bellUnread", { count: unread }) : t("notifications.bell")}</span>
        {badge ? (
          <span
            aria-hidden="true"
            style={{
              minWidth: "1.5em",
              padding: "0 var(--space-1)",
              borderRadius: "999px",
              background: "var(--color-danger)",
              color: "var(--color-bg-canvas)",
              fontWeight: 700,
              textAlign: "center",
            }}
          >
            {badge}
          </span>
        ) : null}
      </button>

      {open ? (
        <section
          id={panelId}
          aria-label={t("notifications.title")}
          style={{
            position: "absolute",
            insetInlineEnd: 0,
            zIndex: 10,
            marginTop: "var(--space-1)",
            width: "min(22rem, 90vw)",
            maxHeight: "70vh",
            overflowY: "auto",
            background: "var(--color-bg-canvas)",
            border: "1px solid var(--color-focus-ring)",
            borderRadius: "var(--radius-md)",
            padding: "var(--space-3)",
            display: "grid",
            gap: "var(--space-2)",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "var(--space-2)" }}>
            <h2 style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>{t("notifications.title")}</h2>
            <button type="button" onClick={() => setOpen(false)} style={buttonStyle("ghost")}>
              {t("notifications.close")}
            </button>
          </div>
          <div aria-live="polite" style={{ display: "grid", gap: "var(--space-2)" }}>
            {status === "loading" ? <p style={{ margin: 0 }}>{t("notifications.loading")}</p> : null}
            {status === "error" ? (
              <p style={{ margin: 0 }}>
                {t("notifications.error")}{" "}
                <button type="button" onClick={() => void load()} style={buttonStyle("ghost")}>
                  {t("notifications.retry")}
                </button>
              </p>
            ) : null}
            {state?.offline ? <p style={{ margin: 0 }}>{t("notifications.offline")}</p> : null}
            {queuedNote ? <p style={{ margin: 0 }}>{t("notifications.queued")}</p> : null}
            {status === "ready" && state && state.list.notifications.length === 0 ? (
              <p style={{ margin: 0 }}>{t("notifications.empty")}</p>
            ) : null}
          </div>
          {state && state.list.notifications.length > 0 ? (
            <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "var(--space-2)" }}>
              {state.list.notifications.map((n) => {
                const href = hrefFor(n, audience);
                return (
                  <li
                    key={n.id}
                    style={{
                      display: "grid",
                      gridTemplateColumns: "auto 1fr",
                      gap: "var(--space-2)",
                      alignItems: "start",
                      padding: "var(--space-2)",
                      borderRadius: "var(--radius-md)",
                      border: "1px solid var(--color-focus-ring)",
                      fontWeight: n.read ? 400 : 700,
                    }}
                  >
                    <span aria-hidden="true" style={{ fontSize: "24px", lineHeight: 1 }}>
                      {iconFor(n.kind)}
                    </span>
                    <div style={{ display: "grid", gap: "var(--space-1)" }}>
                      <p style={{ margin: 0 }} dir="auto">
                        {n.read ? null : <strong>{t("notifications.newBadge")}: </strong>}
                        {words(n)}
                      </p>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
                        {href ? (
                          <Link href={href} onClick={() => void seen(n)} style={buttonStyle("primary")}>
                            {t("notifications.open")}
                          </Link>
                        ) : null}
                        {n.read ? (
                          <span>
                            <span aria-hidden="true">✓ </span>
                            {t("notifications.read")}
                          </span>
                        ) : (
                          <button type="button" onClick={() => void seen(n)} style={buttonStyle("ghost")}>
                            {t("notifications.markRead")}
                          </button>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
