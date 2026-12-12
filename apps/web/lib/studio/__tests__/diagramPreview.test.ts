// The Studio draft diagram preview: the resolver (asset id -> state) with a fake fetch, and the view
// rendered to static HTML (react-dom/server; no jsdom). A valid diagram is drawn by the learner
// player's renderer (an <img> on a blob: URL — never injected markup), invalid data is an error state
// rather than a crash, the preview follows the edit state, and it is always marked as a draft.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { DiagramPreviewView, type DiagramPreviewViewState } from "@/app/studio/DiagramPreview";

import { createTranslator } from "../../i18n/translate";
import { assetIdProblem, diagramBytesProblem, previewAlt, resolveDiagramPreview, type DiagramBytes } from "../diagramPreview";

const t = createTranslator("en");
const ID_A = "1b4e28ba-2fa1-11d2-883f-0016d3cca427";
const ID_B = "6fa459ea-ee8a-3ca4-894e-db77e160355e";
const ID_BAD = "0f8fad5b-d9cb-469f-a165-70867728950e";
const enc = (s: string) => new TextEncoder().encode(s);
const SVG = enc('<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle r="4"/></svg>');
const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13]);

function fakeServer(assets: Record<string, DiagramBytes>) {
  const content = vi.fn(async (id: string) => {
    const found = assets[id];
    if (!found) throw Object.assign(new Error("not found"), { status: 404 });
    return found;
  });
  return { content };
}

const html = (state: DiagramPreviewViewState, extra: { url?: string | null; alt?: string; drawFailed?: boolean } = {}) =>
  renderToStaticMarkup(createElement(DiagramPreviewView, { state, url: extra.url ?? null, alt: extra.alt ?? "", drawFailed: extra.drawFailed, t }));

describe("resolving a draft diagram", () => {
  it("returns the bytes of a valid registered SVG or PNG", async () => {
    const deps = fakeServer({ [ID_A]: { mime: "image/svg+xml", data: SVG }, [ID_B]: { mime: "image/png", data: PNG } });
    expect(await resolveDiagramPreview(`  ${ID_A} `, deps)).toMatchObject({ status: "ready", assetId: ID_A, mime: "image/svg+xml" });
    expect(await resolveDiagramPreview(ID_B, deps)).toMatchObject({ status: "ready", mime: "image/png" });
    expect(deps.content).toHaveBeenCalledWith(ID_A);
  });

  it("is empty with no asset id, and never fetches", async () => {
    const deps = fakeServer({});
    expect(await resolveDiagramPreview("   ", deps)).toEqual({ status: "empty" });
    expect(deps.content).not.toHaveBeenCalled();
  });

  it("turns every kind of invalid data into an error state instead of throwing", async () => {
    const deps = fakeServer({
      [ID_A]: { mime: "image/svg+xml", data: enc("<html><script>alert(1)</script></html>") },
      [ID_B]: { mime: "audio/mpeg", data: new Uint8Array([1, 2, 3]) },
      [ID_BAD]: { mime: "image/png", data: new Uint8Array() },
    });
    expect(await resolveDiagramPreview("not an id", deps)).toMatchObject({ status: "error", reason: "studio.sections.preview.errors.notAnId" });
    expect(await resolveDiagramPreview(ID_A, deps)).toMatchObject({ status: "error", reason: "studio.sections.preview.errors.corrupt" });
    expect(await resolveDiagramPreview(ID_B, deps)).toMatchObject({ status: "error", reason: "studio.sections.preview.errors.notADiagram" });
    expect(await resolveDiagramPreview(ID_BAD, deps)).toMatchObject({ status: "error", reason: "studio.sections.preview.errors.empty" });
    expect(await resolveDiagramPreview("0f8fad5b-d9cb-469f-a165-000000000000", deps)).toMatchObject({ status: "error", reason: "studio.sections.preview.errors.notFound" });
    const offline = { content: async () => Promise.reject(Object.assign(new Error("x"), { status: 0 })) };
    expect(await resolveDiagramPreview(ID_A, offline)).toMatchObject({ status: "error", reason: "studio.sections.preview.errors.offline" });
  });

  it("follows the edit state: a changed asset id resolves to the new diagram", async () => {
    const deps = fakeServer({ [ID_A]: { mime: "image/svg+xml", data: SVG }, [ID_B]: { mime: "image/png", data: PNG } });
    const first = await resolveDiagramPreview(ID_A, deps);
    const second = await resolveDiagramPreview(ID_B, deps);
    const third = await resolveDiagramPreview(`${ID_B}x`, deps);
    expect(first).toMatchObject({ status: "ready", assetId: ID_A, mime: "image/svg+xml" });
    expect(second).toMatchObject({ status: "ready", assetId: ID_B, mime: "image/png" });
    expect(third).toMatchObject({ status: "error", reason: "studio.sections.preview.errors.notAnId" });
    expect(deps.content.mock.calls.map((c) => c[0])).toEqual([ID_A, ID_B]);
  });

  it("checks bytes against the learner player's rule, and ids against the content route", () => {
    expect(diagramBytesProblem("image/svg+xml", enc("﻿<!-- made by hand --><svg viewBox='0 0 1 1'/>"))).toBeNull();
    expect(diagramBytesProblem("image/svg+xml", enc("just text"))).toBe("studio.sections.preview.errors.corrupt");
    expect(diagramBytesProblem("image/png", enc("not a png"))).toBe("studio.sections.preview.errors.corrupt");
    expect(diagramBytesProblem("text/html", enc("<svg/>"))).toBe("studio.sections.preview.errors.notADiagram");
    expect(assetIdProblem(ID_A)).toBeNull();
    expect(assetIdProblem("pack/diagrams/a.svg")).toBe("studio.sections.preview.errors.notAnId");
  });

  it("uses the alt text the author has written, in locale order", () => {
    expect(previewAlt({ ur: "", en: "A circle" }, ["ur", "en"])).toBe("A circle");
    expect(previewAlt({ ur: "دائرہ", en: "A circle" }, ["ur", "en"])).toBe("دائرہ");
    expect(previewAlt({ fr: " Un cercle " }, ["ur"])).toBe("Un cercle");
    expect(previewAlt({}, ["ur"])).toBe("");
  });
});

describe("the preview view", () => {
  const ready: DiagramPreviewViewState = { status: "ready", assetId: ID_A, mime: "image/svg+xml", data: SVG };

  it("renders a valid diagram through the shared <img> renderer, marked as a draft", () => {
    const out = html(ready, { url: "blob:http://localhost/abc", alt: "A circle of radius 4" });
    expect(out).toContain('<img src="blob:http://localhost/abc" alt="A circle of radius 4"');
    expect(out).toContain(`data-preview-asset="${ID_A}"`);
    expect(out).toContain('data-preview-status="ready"');
    expect(out).toContain("data-draft-marker");
    expect(out).toContain("Draft — not reviewed or published");
    // The SVG's own markup is never injected into the page.
    expect(out).not.toContain("<svg");
    expect(out).not.toContain("<circle");
    expect(out).not.toMatch(/approve|publish now|submit/i);
  });

  it("shows an error, not a picture, for invalid data — and still marks the draft", () => {
    const out = html({ status: "error", assetId: ID_A, reason: "studio.sections.preview.errors.corrupt" });
    expect(out).toContain('role="alert"');
    expect(out).toContain("does not contain a valid picture");
    expect(out).toContain('data-preview-status="error"');
    expect(out).not.toContain("<img");
    expect(out).toContain("data-draft-marker");
    const undrawable = html(ready, { url: "blob:x", alt: "A", drawFailed: true });
    expect(undrawable).toContain("could not draw this diagram");
    expect(undrawable).not.toContain("<img");
  });

  it("updates when the edit state changes", () => {
    const before = html(ready, { url: "blob:one", alt: "First wording" });
    const after = html({ status: "ready", assetId: ID_B, mime: "image/png", data: PNG }, { url: "blob:two", alt: "Second wording" });
    expect(before).toContain('alt="First wording"');
    expect(after).toContain('alt="Second wording"');
    expect(after).toContain(`data-preview-asset="${ID_B}"`);
    expect(after).not.toContain("blob:one");
    expect(html({ status: "loading" })).toContain("Loading the preview");
    expect(html({ status: "empty" })).toContain("enter its registered asset id");
    // No alt text yet: the author is told, the picture is still shown.
    const noAlt = html(ready, { url: "blob:one", alt: "" });
    expect(noAlt).toContain("No alt text yet");
    expect(noAlt).toContain("<img");
  });
});
