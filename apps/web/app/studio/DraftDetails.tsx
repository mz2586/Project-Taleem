"use client";
// The rest of a draft that the gates require: keywords, the offline package id, the AI teacher's
// instructions (AI teaching object), and the recorded audio of the student explanation. Shown only
// to a subject author on a draft; saves are minimal PATCHes guarded by If-Match. Audio is registered
// through the media registry (scanned) before its storage key is attached; the accessibility gate
// accepts only registered, clean recordings.
import { useId, useMemo, useState, type FormEvent } from "react";

import { FormError, FormNotice, TextField } from "@/components/form";
import { Button } from "@/design-system/Button";
import type { MessageKey } from "@/lib/i18n/messages";
import { useLocale } from "@/lib/i18n/useLocale";
import { studioApi, type LessonView } from "@/lib/studio-api";
import { bytesToBase64, detailsOf, detailsPatch, mediaKindFor, prefilledDetails, type DetailsDraft } from "@/lib/studio/sections";

import { fileBytes, guardedSave, problemDetail } from "./LocFields";
import { TextAreaField } from "./controls";

const box = { border: "1px solid var(--color-focus-ring)", borderRadius: "var(--radius-md)", padding: "var(--space-4)", display: "grid", gap: "var(--space-3)" } as const;

const TEXT_FIELDS: { key: keyof DetailsDraft; label: MessageKey; lines?: boolean; hint?: MessageKey }[] = [
  { key: "keywords", label: "studio.details.keywords", hint: "studio.details.commaHint" },
  { key: "offlinePackage", label: "studio.details.offlinePackage" },
  { key: "learningGoals", label: "studio.details.learningGoals", hint: "studio.details.commaHint" },
  { key: "teachingStrategy", label: "studio.details.teachingStrategy", lines: true },
  { key: "questioningStrategy", label: "studio.details.questioningStrategy", lines: true },
  { key: "hintPolicy", label: "studio.details.hintPolicy", lines: true },
  { key: "escalationRules", label: "studio.details.escalationRules", lines: true, hint: "studio.details.linesHint" },
  { key: "forbiddenBehaviours", label: "studio.details.forbiddenBehaviours", lines: true, hint: "studio.details.linesHint" },
  { key: "misconceptionDetectors", label: "studio.details.misconceptionDetectors", lines: true, hint: "studio.details.linesHint" },
];

export function DraftDetails({
  lesson,
  locales,
  onSaved,
  onReload,
}: {
  lesson: LessonView;
  locales: string[];
  onSaved: (updated: LessonView) => void;
  onReload: () => void;
}) {
  const { t } = useLocale();
  const base = useId();
  const original = useMemo(() => detailsOf(lesson), [lesson]);
  const [edited, setEdited] = useState<DetailsDraft>(() => prefilledDetails(lesson));
  const [files, setFiles] = useState<Record<string, File | null>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const audio = lesson.student_explanation?.audio_ref ?? {};

  const patchWith = async (patch: Parameters<typeof studioApi.patch>[1], done: MessageKey) => {
    if (!lesson.etag) return setStale(true);
    const etag = lesson.etag;
    const outcome = await guardedSave(() => studioApi.patch(lesson.lesson_id, patch, etag));
    if (outcome.kind === "stale") return setStale(true);
    if (outcome.kind === "refused") return setFailure(t("studio.actions.refused", { detail: outcome.detail }));
    setNotice(t(done));
    onSaved(outcome.value);
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setNotice(null);
    setFailure(null);
    const patch = detailsPatch(original, edited);
    if (!patch) return setNotice(t("studio.edit.noChanges"));
    setBusy(true);
    await patchWith(patch, "studio.edit.saved");
    setBusy(false);
  };

  const uploadAudio = async (locale: string) => {
    setNotice(null);
    setFailure(null);
    const file = files[locale];
    const kind = file ? mediaKindFor(file.type, "audio") : null;
    if (!file || !kind) return setFailure(t("studio.details.audioBadFile"));
    setBusy(true);
    try {
      const asset = await studioApi.registerMedia({
        kind,
        mime: file.type,
        content_base64: bytesToBase64(await fileBytes(file)),
        origin: "authored",
        license: "Taleem original",
        ...(lesson.curriculum_pack ? { pack: lesson.curriculum_pack } : {}),
      });
      if (asset.scan_status !== "clean") {
        setFailure(t("studio.sections.flagged", { reasons: (asset.scan_reasons ?? []).join(", ") }));
      } else {
        await patchWith({ audio: { student_explanation: { [locale]: asset.storage_key } } }, "studio.details.audioAttached");
      }
    } catch (x) {
      setFailure(t("studio.actions.refused", { detail: problemDetail(x) }));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby={`${base}-h`} style={box}>
      <h2 id={`${base}-h`} style={{ margin: 0 }}>
        {t("studio.details.heading")}
      </h2>
      <p style={{ margin: 0 }}>{t("studio.details.intro")}</p>
      <form onSubmit={(e) => void onSubmit(e)} noValidate style={{ display: "grid", gap: "var(--space-3)" }}>
        {TEXT_FIELDS.map(({ key, label, lines, hint }) =>
          lines ? (
            <TextAreaField
              key={key}
              id={`${base}-${key}`}
              label={t(label)}
              hint={hint ? t(hint) : undefined}
              rows={2}
              value={edited[key]}
              onChange={(e) => setEdited((cur) => ({ ...cur, [key]: e.target.value }))}
            />
          ) : (
            <TextField
              key={key}
              id={`${base}-${key}`}
              label={t(label)}
              hint={hint ? t(hint) : undefined}
              dir="ltr"
              value={edited[key]}
              onChange={(e) => setEdited((cur) => ({ ...cur, [key]: e.target.value }))}
            />
          ),
        )}
        <div>
          <Button type="submit" variant="brand" label={t("studio.details.save")} loading={busy} disabled={stale} />
        </div>
      </form>

      <h3 style={{ margin: 0 }}>{t("studio.details.audioHeading")}</h3>
      <p style={{ margin: 0 }}>{t("studio.details.audioIntro")}</p>
      {locales.map((locale) => (
        <div key={locale} style={{ display: "grid", gap: "var(--space-1)" }}>
          <label htmlFor={`${base}-audio-${locale}`}>{t("studio.details.audioFor", { locale })}</label>
          <span>{audio[locale] ? t("studio.details.audioPresent", { ref: audio[locale] }) : t("studio.details.audioMissing")}</span>
          <input
            id={`${base}-audio-${locale}`}
            type="file"
            accept="audio/mpeg,audio/ogg,audio/mp4"
            onChange={(e) => setFiles((cur) => ({ ...cur, [locale]: e.target.files?.[0] ?? null }))}
          />
          <div>
            <Button
              variant="ghost"
              label={t("studio.details.audioUploadFor", { locale })}
              loading={busy}
              disabled={stale || !files[locale]}
              onClick={() => void uploadAudio(locale)}
            />
          </div>
        </div>
      ))}

      <div aria-live="polite" style={{ display: "grid", gap: "var(--space-2)" }}>
        {notice ? <FormNotice message={notice} /> : null}
        {failure ? <FormError message={failure} /> : null}
        {stale ? (
          <>
            <FormError message={t("studio.edit.stale")} />
            <div>
              <Button variant="ghost" label={t("studio.edit.reload")} onClick={onReload} />
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
}
