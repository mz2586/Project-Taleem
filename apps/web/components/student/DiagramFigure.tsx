// The one diagram renderer: a lesson diagram drawn from a blob: URL of verified bytes through <img>.
// An <img> never runs an SVG's scripts and never lets it load other resources, so author-supplied SVG
// is safe to show without parsing or injecting it as markup. Used by the learner lesson player
// (LessonMedia.tsx) and by the Studio draft preview (app/studio/DiagramPreview.tsx).
import type { ReactNode } from "react";

export function DiagramFigure({
  url,
  alt,
  caption,
  onError,
  dataAttributes,
}: {
  url: string;
  alt: string;
  caption?: ReactNode;
  /** The browser could not decode the bytes. */
  onError?: () => void;
  dataAttributes?: Record<`data-${string}`, string>;
}) {
  return (
    <figure {...dataAttributes} style={{ margin: 0, display: "grid", gap: "var(--space-1)" }}>
      {/* A blob: URL from verified bytes; next/image cannot serve it. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={url} alt={alt} onError={onError} style={{ maxWidth: "100%", height: "auto", background: "var(--color-bg-canvas)" }} />
      {caption ? <figcaption style={{ fontSize: "var(--font-size-body-min)", opacity: 0.85 }}>{caption}</figcaption> : null}
    </figure>
  );
}
