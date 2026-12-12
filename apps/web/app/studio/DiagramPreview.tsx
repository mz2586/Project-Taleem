"use client";
// A live preview of a draft diagram inside the Studio section form, drawn by the learner player's own
// renderer (components/student/DiagramFigure.tsx: a blob: URL in an <img>, so an SVG's scripts never
// run). It follows the form as the author edits — the asset id (refetched after a short pause) and
// the alt text (applied at once) — before anything is saved. Invalid data shows an error, never a
// crash. The preview is always labelled a draft: it does not save, submit, approve or publish.
import { useEffect, useState } from "react";

import { DiagramFigure } from "@/components/student/DiagramFigure";
import { FormError, FormNotice } from "@/components/form";
import { useLocale } from "@/lib/i18n/useLocale";
import type { Translator } from "@/lib/i18n/translate";
import { studioApi } from "@/lib/studio-api";
import { previewAlt, resolveDiagramPreview, type DiagramPreviewDeps, type DiagramPreviewState } from "@/lib/studio/diagramPreview";

/** How long the asset id must stay unchanged before it is fetched (typing an id is many edits). */
const SETTLE_MS = 300;

export type DiagramPreviewViewState = DiagramPreviewState | { status: "loading" };

const box = { border: "1px dashed var(--color-focus-ring)", borderRadius: "var(--radius-md)", padding: "var(--space-3)", display: "grid", gap: "var(--space-2)", minWidth: 0 } as const;

/** What the preview shows for one state. Pure: rendered to static markup in the unit suite. */
export function DiagramPreviewView({
  state,
  url,
  alt,
  drawFailed = false,
  onDrawError,
  t,
}: {
  state: DiagramPreviewViewState;
  /** The blob: URL of the ready state's bytes (null until it is made). */
  url: string | null;
  alt: string;
  drawFailed?: boolean;
  onDrawError?: () => void;
  t: Translator;
}) {
  let body;
  if (state.status === "empty") body = <p style={{ margin: 0 }}>{t("studio.sections.preview.empty")}</p>;
  else if (state.status === "loading") body = <FormNotice message={t("studio.sections.preview.loading")} />;
  else if (state.status === "error") body = <FormError message={t(state.reason)} />;
  else if (drawFailed) body = <FormError message={t("studio.sections.preview.errors.undrawable")} />;
  else
    body = (
      <>
        {url ? <DiagramFigure url={url} alt={alt} onError={onDrawError} dataAttributes={{ "data-preview-asset": state.assetId }} /> : null}
        {alt ? null : <p style={{ margin: 0 }}>{t("studio.sections.preview.noAlt")}</p>}
      </>
    );
  return (
    <section aria-label={t("studio.sections.preview.heading")} data-draft-preview="" data-preview-status={drawFailed && state.status === "ready" ? "error" : state.status} style={box}>
      <strong>{t("studio.sections.preview.heading")}</strong>
      <p data-draft-marker="" style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>
        {t("studio.sections.preview.draftNote")}
      </p>
      <div aria-live="polite" style={{ display: "grid", gap: "var(--space-2)", minWidth: 0 }}>
        {body}
      </div>
    </section>
  );
}

const studioDeps: DiagramPreviewDeps = { content: (id) => studioApi.mediaContent(id) };

/** The preview for the form's current (unsaved) asset id and alt text. */
export function DiagramPreview({ assetId, alt, locales, deps = studioDeps }: { assetId: string; alt: Record<string, string>; locales: readonly string[]; deps?: DiagramPreviewDeps }) {
  const { t, locale } = useLocale();
  const id = assetId.trim();
  const [state, setState] = useState<DiagramPreviewViewState>({ status: "empty" });
  const [url, setUrl] = useState<string | null>(null);
  const [drawFailed, setDrawFailed] = useState(false);

  // Follow the asset id: settle, fetch, check. A newer id always wins over a slower older fetch.
  useEffect(() => {
    setDrawFailed(false);
    if (!id) {
      setState({ status: "empty" });
      return;
    }
    setState({ status: "loading" });
    let alive = true;
    const timer = setTimeout(() => {
      void resolveDiagramPreview(id, deps).then((next) => {
        if (alive) setState(next);
      });
    }, SETTLE_MS);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [id, deps]);

  // Ready bytes become a blob: URL, revoked when they change or the form closes.
  const ready = state.status === "ready" ? state : null;
  useEffect(() => {
    if (!ready || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
      setUrl(null);
      return;
    }
    const made = URL.createObjectURL(new Blob([ready.data.slice()], { type: ready.mime }));
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [ready]);

  const shownAlt = previewAlt(alt, [locale, ...locales]);
  return <DiagramPreviewView state={state} url={url} alt={shownAlt} drawFailed={drawFailed} onDrawError={() => setDrawFailed(true)} t={t} />;
}
