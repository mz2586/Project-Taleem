// A live preview of a draft diagram, from the author's unsaved form state (the asset id and alt text
// typed so far — not the saved lesson). Pure apart from the injected fetch (tested with fakes).
//
// The bytes come from GET /v1/studio/media/{id}/content, which serves clean (scanned) assets only.
// They are then held to the same rule as the learner lesson player (lib/student/lessonMedia.ts
// `playableMime`): only image kinds a player renders, and the preview shows them exactly the way the
// player does — a blob: URL in an <img> (components/student/DiagramFigure.tsx), where an SVG's
// scripts never run and it cannot fetch anything. Nothing here is ever injected as markup.
//
// Bad data never throws: every failure becomes an error state with a message key.

import type { MessageKey } from "../i18n/messages";
import { playableMime } from "../student/lessonMedia";

export interface DiagramBytes {
  mime: string;
  data: Uint8Array;
}

export type DiagramPreviewState =
  | { status: "empty" }
  | { status: "ready"; assetId: string; mime: string; data: Uint8Array }
  | { status: "error"; assetId: string; reason: MessageKey };

export interface DiagramPreviewDeps {
  /** The bytes of a clean registered asset; rejects (e.g. 404) when there is none to show. */
  content: (assetId: string) => Promise<DiagramBytes>;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The alt text to show: the first of `locales` the author has written, else any written one. */
export function previewAlt(alt: Record<string, string>, locales: readonly string[]): string {
  for (const l of locales) {
    const v = alt[l]?.trim();
    if (v) return v;
  }
  return Object.values(alt).find((v) => v.trim() !== "")?.trim() ?? "";
}

/** Why an asset id cannot be previewed, or null. The content route only knows registered ids. */
export function assetIdProblem(assetId: string): MessageKey | null {
  const id = assetId.trim();
  if (!id) return null;
  return UUID.test(id) ? null : "studio.sections.preview.errors.notAnId";
}

function startsWith(data: Uint8Array, sig: number[], at = 0): boolean {
  return data.length >= at + sig.length && sig.every((b, i) => data[at + i] === b);
}

/**
 * Why these bytes are not a diagram a lesson player can draw, or null. The MIME must be one the
 * learner player renders as an image, and the bytes must look like that format (a file renamed to
 * .svg, an empty blob or a truncated upload is caught here rather than shown as a broken picture).
 */
export function diagramBytesProblem(mime: string, data: Uint8Array): MessageKey | null {
  if (!mime.startsWith("image/") || !playableMime(mime)) return "studio.sections.preview.errors.notADiagram";
  if (data.length === 0) return "studio.sections.preview.errors.empty";
  switch (mime) {
    case "image/png":
      return startsWith(data, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]) ? null : "studio.sections.preview.errors.corrupt";
    case "image/jpeg":
      return startsWith(data, [0xff, 0xd8, 0xff]) ? null : "studio.sections.preview.errors.corrupt";
    case "image/gif":
      return startsWith(data, [0x47, 0x49, 0x46, 0x38]) ? null : "studio.sections.preview.errors.corrupt";
    case "image/webp":
      return startsWith(data, [0x52, 0x49, 0x46, 0x46]) && startsWith(data, [0x57, 0x45, 0x42, 0x50], 8) ? null : "studio.sections.preview.errors.corrupt";
    case "image/svg+xml": {
      // A well-formed SVG document has an <svg> root; only the head is decoded (cheap, never parsed as HTML).
      const head = new TextDecoder("utf-8", { fatal: false }).decode(data.subarray(0, 4096)).replace(/^﻿/, "");
      return /^\s*(<\?xml[^>]*>\s*)?(<!--[\s\S]*?-->\s*)*(<!DOCTYPE[^>]*>\s*)?(<!--[\s\S]*?-->\s*)*<svg[\s>]/i.test(head) ? null : "studio.sections.preview.errors.corrupt";
    }
    default:
      return null;
  }
}

/**
 * The preview for the asset id in the form right now. Never rejects. The alt text is not part of it:
 * it changes with every keystroke and is applied when drawing (`previewAlt`), with no refetch.
 */
export async function resolveDiagramPreview(rawAssetId: string, deps: DiagramPreviewDeps): Promise<DiagramPreviewState> {
  const assetId = rawAssetId.trim();
  if (!assetId) return { status: "empty" };
  const idProblem = assetIdProblem(assetId);
  if (idProblem) return { status: "error", assetId, reason: idProblem };
  let found: DiagramBytes;
  try {
    found = await deps.content(assetId);
  } catch (x) {
    const status = (x as { status?: unknown } | null)?.status;
    return { status: "error", assetId, reason: status === 0 ? "studio.sections.preview.errors.offline" : "studio.sections.preview.errors.notFound" };
  }
  const mime = (found.mime || "").split(";")[0]!.trim().toLowerCase();
  const problem = diagramBytesProblem(mime, found.data);
  if (problem) return { status: "error", assetId, reason: problem };
  return { status: "ready", assetId, mime, data: found.data };
}
