"use client";
// A lesson's diagrams and recorded explanation, from a saved package on this phone when there is one
// (offline, or simply to spare a slow connection), else from the network when online
// (lib/student/lessonMedia.ts). Renders nothing when the lesson has no media — or none is reachable —
// so the lesson always plays from its text. Bytes become blob: URLs (revoked on unmount); an image
// is shown through <img>, which never runs an SVG's scripts.
import { useEffect, useState } from "react";

import { useLocale } from "@/lib/i18n/useLocale";
import { currentlyOnline } from "@/lib/offline";
import { sha256Hex } from "@/lib/offline/sha256";
import { resolveLessonMedia, type PlayableMedia } from "@/lib/student/lessonMedia";
import { getOfflineClient } from "@/lib/student/offlineClient";
import { lessonMediaHttp } from "@/lib/student/offlineCurriculum";

type Shown = PlayableMedia & { url: string };

export function LessonMedia({
  lessonId,
  objectiveCode,
  locale,
}: {
  lessonId?: string | null;
  objectiveCode?: string | null;
  locale?: string | null;
}) {
  const { t } = useLocale();
  const [items, setItems] = useState<Shown[]>([]);

  useEffect(() => {
    setItems([]);
    if (!lessonId && !objectiveCode) return;
    if (typeof indexedDB === "undefined" || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return;
    let alive = true;
    let urls: string[] = [];
    const client = getOfflineClient();
    void resolveLessonMedia(
      { lessonId: lessonId ?? null, objectiveCode: objectiveCode ?? null, locale: locale ?? null },
      {
        local: (id) => client.curriculum.mediaForLesson(id),
        online: currentlyOnline,
        remoteList: (q) => lessonMediaHttp.list(q),
        remoteBytes: (assetId) => lessonMediaHttp.bytes(assetId),
        sha256Hex: (bytes) => sha256Hex(bytes),
      },
    )
      .then((list) => {
        if (!alive) return;
        const shown = list.map((m) => ({ ...m, url: URL.createObjectURL(new Blob([m.data.slice()], { type: m.mime })) }));
        urls = shown.map((m) => m.url);
        setItems(shown);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
      for (const url of urls) URL.revokeObjectURL(url);
    };
  }, [lessonId, objectiveCode, locale]);

  if (items.length === 0) return null;
  return (
    <section aria-label={t("student.session.media.label")} data-lesson-media="" style={{ display: "grid", gap: "var(--space-2)", minWidth: 0 }}>
      {items.map((m) =>
        m.role === "diagram" ? (
          <figure key={m.assetId} data-media-source={m.source} style={{ margin: 0, display: "grid", gap: "var(--space-1)" }}>
            {/* A blob: URL from verified bytes; next/image cannot serve it. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={m.url} alt={m.alt} style={{ maxWidth: "100%", height: "auto", background: "var(--color-bg-canvas)" }} />
            {m.source === "phone" ? (
              <figcaption style={{ fontSize: "var(--font-size-body-min)", opacity: 0.85 }}>{t("student.session.media.fromPhone")}</figcaption>
            ) : null}
          </figure>
        ) : (
          <div key={m.assetId} data-media-source={m.source} style={{ display: "grid", gap: "var(--space-1)" }}>
            <span id={`media-${m.assetId.replace(/[^A-Za-z0-9_-]/g, "_")}`}>{t("student.session.media.audio")}</span>
            {/* The recording reads the lesson's own explanation, which is on screen as text beside it. */}
            {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
            <audio controls preload="metadata" src={m.url} aria-labelledby={`media-${m.assetId.replace(/[^A-Za-z0-9_-]/g, "_")}`} style={{ maxWidth: "100%" }} />
          </div>
        ),
      )}
    </section>
  );
}
