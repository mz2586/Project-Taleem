"use client";
// The draft's list sections — diagrams, activities, practice questions, homework, hints,
// misconceptions, remediation routes and worked examples — edited one entry at a time. Shown only to
// a subject author on a draft; the server also refuses anyone but the draft's author, and anything
// outside the draft state. Every save carries If-Match: if someone else saved first, nothing is
// overwritten and the author is asked to reload. Nothing here submits, approves or publishes.
import { useId, useState, type FormEvent } from "react";

import { FormError, FormNotice, TextField } from "@/components/form";
import { Button } from "@/design-system/Button";
import { useLocale } from "@/lib/i18n/useLocale";
import type { MessageKey } from "@/lib/i18n/messages";
import { ITEM_SECTIONS, SECTIONS, studioApi, type AssessmentItemView, type ItemSection, type LessonView, type Section } from "@/lib/studio-api";
import {
  ITEM_KINDS,
  bytesToBase64,
  emptyItemDraft,
  emptySimple,
  entryLabel,
  itemDraftErrors,
  itemWording,
  mediaKindFor,
  rewordErrors,
  rewordedItemIn,
  simpleDraftErrors,
  simpleDraftOf,
  toItemIn,
  toSimpleIn,
  type ItemDraft,
  type ItemKind,
  type ItemWording,
  type SimpleDraft,
  type SimpleSection,
} from "@/lib/studio/sections";

import { DiagramPreview } from "./DiagramPreview";
import { LocFields, fileBytes, guardedSave, problemDetail, type Loc } from "./LocFields";
import { SelectField } from "./controls";

/** The fewest entries automated validation accepts per section (worked examples: developing+ only). */
const MINIMUM: Record<Section, number> = {
  visual_concepts: 1,
  interactive_activities: 1,
  practice_questions: 3,
  homework: 1,
  hints: 1,
  common_misconceptions: 1,
  adaptive_remediation: 1,
  worked_examples: 0,
};

const isItemSection = (s: Section): s is ItemSection => (ITEM_SECTIONS as readonly string[]).includes(s);

type Editing = { section: Section; index: number | null } | null;

const box = { border: "1px solid var(--color-focus-ring)", borderRadius: "var(--radius-md)", padding: "var(--space-3)", display: "grid", gap: "var(--space-3)" } as const;

export function DraftSections({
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
  const [editing, setEditing] = useState<Editing>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const first = locales[0] ?? "";

  const entriesOf = (section: Section): unknown[] => (lesson[section] as unknown[] | undefined) ?? [];

  /** Run one guarded edit; `done` names the notice on success. */
  const save = async (call: (etag: string) => Promise<LessonView>, done: MessageKey): Promise<boolean> => {
    setNotice(null);
    setFailure(null);
    if (!lesson.etag) {
      setStale(true);
      return false;
    }
    setBusy(true);
    const etag = lesson.etag;
    const outcome = await guardedSave(() => call(etag));
    setBusy(false);
    if (outcome.kind === "stale") setStale(true);
    if (outcome.kind === "refused") setFailure(t("studio.actions.refused", { detail: outcome.detail }));
    if (outcome.kind !== "ok") return false;
    setNotice(t(done));
    setEditing(null);
    onSaved(outcome.value);
    return true;
  };

  const status = (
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
  );

  return (
    <section aria-labelledby={`${base}-h`} style={{ ...box, padding: "var(--space-4)" }}>
      <h2 id={`${base}-h`} style={{ margin: 0 }}>
        {t("studio.sections.heading")}
      </h2>
      <p style={{ margin: 0 }}>{t("studio.sections.intro")}</p>
      {status}
      {SECTIONS.map((section) => {
        const entries = entriesOf(section);
        const name = t(`studio.sections.names.${section}`);
        const short = entries.length < MINIMUM[section];
        const open = editing?.section === section;
        return (
          <section key={section} aria-labelledby={`${base}-${section}`} style={box}>
            <h3 id={`${base}-${section}`} style={{ margin: 0 }}>
              {name}
            </h3>
            <p style={{ margin: 0 }}>
              {t("studio.sections.count", { count: entries.length })}
              {short ? (
                <span style={{ color: "var(--color-danger)" }}>
                  {" "}
                  <span aria-hidden="true">✕ </span>
                  {t("studio.sections.needs", { min: MINIMUM[section] })}
                </span>
              ) : null}
            </p>
            {entries.length > 0 ? (
              <ol style={{ margin: 0, display: "grid", gap: "var(--space-2)" }}>
                {entries.map((entry, index) => {
                  const label = entryLabel(section, entry, first);
                  return (
                    <li key={index} style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)", alignItems: "center" }}>
                      <span lang={first} style={{ flex: "1 1 16rem" }}>
                        {isItemSection(section) ? <code>{(entry as AssessmentItemView).type} · </code> : null}
                        {label}
                      </span>
                      <Button
                        variant="ghost"
                        label={t("studio.sections.editEntry", { section: name, n: index + 1 })}
                        disabled={busy || stale}
                        onClick={() => setEditing({ section, index })}
                      />
                      <Button
                        variant="ghost"
                        label={t("studio.sections.removeEntry", { section: name, n: index + 1 })}
                        disabled={busy || stale}
                        onClick={() => void save((etag) => studioApi.removeEntry(lesson.lesson_id, section, index, etag), "studio.sections.removed")}
                      />
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p style={{ margin: 0 }}>{t("studio.sections.empty")}</p>
            )}
            {open && editing ? (
              isItemSection(section) ? (
                editing.index === null ? (
                  <ItemForm
                    idBase={`${base}-${section}-new`}
                    lesson={lesson}
                    locales={locales}
                    busy={busy}
                    onCancel={() => setEditing(null)}
                    onSubmit={(body) => save((etag) => studioApi.addEntry(lesson.lesson_id, section, body, etag), "studio.sections.added")}
                  />
                ) : (
                  <RewordForm
                    idBase={`${base}-${section}-${editing.index}`}
                    item={entries[editing.index] as AssessmentItemView}
                    locales={locales}
                    busy={busy}
                    onCancel={() => setEditing(null)}
                    onSubmit={(w) => {
                      const item = entries[editing.index!] as AssessmentItemView;
                      return save(
                        (etag) => studioApi.replaceEntry(lesson.lesson_id, section, editing.index!, rewordedItemIn(item, w), etag),
                        "studio.sections.saved",
                      );
                    }}
                  />
                )
              ) : (
                <SimpleForm
                  idBase={`${base}-${section}-${editing.index ?? "new"}`}
                  section={section as SimpleSection}
                  initial={editing.index === null ? emptySimple() : simpleDraftOf(section as SimpleSection, entries[editing.index])}
                  lesson={lesson}
                  locales={locales}
                  busy={busy}
                  onCancel={() => setEditing(null)}
                  onSubmit={(d) => {
                    const body = toSimpleIn(section as SimpleSection, d);
                    return editing.index === null
                      ? save((etag) => studioApi.addEntry(lesson.lesson_id, section, body, etag), "studio.sections.added")
                      : save((etag) => studioApi.replaceEntry(lesson.lesson_id, section, editing.index!, body, etag), "studio.sections.saved");
                  }}
                />
              )
            ) : (
              <div>
                <Button
                  variant="ghost"
                  label={t("studio.sections.addTo", { section: name })}
                  disabled={busy || stale}
                  onClick={() => setEditing({ section, index: null })}
                />
              </div>
            )}
          </section>
        );
      })}
    </section>
  );
}

function FormButtons({ busy, onCancel }: { busy: boolean; onCancel: () => void }) {
  const { t } = useLocale();
  return (
    <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
      <Button type="submit" variant="brand" label={t("studio.sections.save")} loading={busy} />
      <Button variant="ghost" label={t("studio.sections.cancel")} onClick={onCancel} />
    </div>
  );
}

// ---- a new item, one of the kinds the learner scorer supports --------------------------------------

function ItemForm({
  idBase,
  lesson,
  locales,
  busy,
  onCancel,
  onSubmit,
}: {
  idBase: string;
  lesson: LessonView;
  locales: string[];
  busy: boolean;
  onCancel: () => void;
  onSubmit: (body: ReturnType<typeof toItemIn>) => Promise<boolean>;
}) {
  const { t } = useLocale();
  const [d, setD] = useState<ItemDraft>(() => emptyItemDraft("mcq", lesson.learning_outcomes[0] ?? ""));
  const [error, setError] = useState<MessageKey | null>(null);
  const set = (patch: Partial<ItemDraft>) => setD((cur) => ({ ...cur, ...patch }));
  const setAt = (key: "entries" | "partners" | "groups", i: number, v: Loc) =>
    setD((cur) => ({ ...cur, [key]: cur[key].map((x, j) => (j === i ? v : x)) }));
  const addRow = () =>
    setD((cur) => ({
      ...cur,
      entries: [...cur.entries, {}],
      partners: cur.kind === "match" ? [...cur.partners, {}] : cur.partners,
      groupOf: cur.kind === "sort" ? [...cur.groupOf, 0] : cur.groupOf,
    }));
  const removeRow = () =>
    setD((cur) => ({
      ...cur,
      entries: cur.entries.slice(0, -1),
      partners: cur.kind === "match" ? cur.partners.slice(0, -1) : cur.partners,
      groupOf: cur.kind === "sort" ? cur.groupOf.slice(0, -1) : cur.groupOf,
      correct: Math.min(cur.correct, Math.max(0, cur.entries.length - 2)),
    }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const problem = itemDraftErrors(d, locales);
    setError(problem);
    if (problem) return;
    if (await onSubmit(toItemIn(d))) setD(emptyItemDraft(d.kind, d.objective));
  };

  const entryLabelKey: MessageKey =
    d.kind === "order" ? "studio.items.step" : d.kind === "match" ? "studio.items.left" : d.kind === "sort" ? "studio.items.card" : "studio.items.option";
  const fixedRows = d.kind === "true_false" || d.kind === "fill";

  return (
    <form onSubmit={(e) => void submit(e)} noValidate style={box}>
      <SelectField id={`${idBase}-kind`} label={t("studio.items.kind")} value={d.kind} onChange={(e) => setD(emptyItemDraft(e.target.value as ItemKind, d.objective))}>
        {ITEM_KINDS.map((k) => (
          <option key={k} value={k}>
            {t(`studio.items.kinds.${k}`)}
          </option>
        ))}
      </SelectField>
      <SelectField id={`${idBase}-objective`} label={t("studio.items.objective")} value={d.objective} onChange={(e) => set({ objective: e.target.value })}>
        <option value="">{t("studio.draft.choose")}</option>
        {lesson.learning_outcomes.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </SelectField>
      <LocFields id={`${idBase}-stem`} label={t("studio.items.stem")} value={d.stem} locales={locales} onChange={(stem) => set({ stem })} multiline />
      {d.kind === "order" ? <p style={{ margin: 0 }}>{t("studio.items.orderHint")}</p> : null}
      {d.entries.map((entry, i) => (
        <fieldset key={i} style={{ ...box, border: "1px dashed var(--color-focus-ring)" }}>
          <legend>{t(entryLabelKey, { n: i + 1 })}</legend>
          <LocFields id={`${idBase}-entry-${i}`} label={t(entryLabelKey, { n: i + 1 })} value={entry} locales={locales} onChange={(v) => setAt("entries", i, v)} />
          {d.kind === "match" ? (
            <LocFields id={`${idBase}-partner-${i}`} label={t("studio.items.right", { n: i + 1 })} value={d.partners[i] ?? {}} locales={locales} onChange={(v) => setAt("partners", i, v)} />
          ) : null}
          {d.kind === "sort" ? (
            <SelectField
              id={`${idBase}-group-of-${i}`}
              label={t("studio.items.groupOf", { n: i + 1 })}
              value={String(d.groupOf[i] ?? 0)}
              onChange={(e) => setD((cur) => ({ ...cur, groupOf: cur.groupOf.map((g, j) => (j === i ? Number(e.target.value) : g)) }))}
            >
              {d.groups.map((_, g) => (
                <option key={g} value={g}>
                  {t("studio.items.group", { n: g + 1 })}
                </option>
              ))}
            </SelectField>
          ) : null}
        </fieldset>
      ))}
      {!fixedRows ? (
        <div style={{ display: "flex", gap: "var(--space-2)", flexWrap: "wrap" }}>
          <Button variant="ghost" label={t("studio.items.addRow")} onClick={addRow} />
          {d.entries.length > 2 ? <Button variant="ghost" label={t("studio.items.removeRow")} onClick={removeRow} /> : null}
        </div>
      ) : null}
      {d.kind === "sort"
        ? d.groups.map((g, i) => (
            <LocFields key={i} id={`${idBase}-groupname-${i}`} label={t("studio.items.group", { n: i + 1 })} value={g} locales={locales} onChange={(v) => setAt("groups", i, v)} />
          ))
        : null}
      {d.kind === "sort" ? (
        <div>
          <Button variant="ghost" label={t("studio.items.addGroup")} onClick={() => set({ groups: [...d.groups, {}] })} />
        </div>
      ) : null}
      {d.kind === "mcq" || d.kind === "true_false" ? (
        <SelectField id={`${idBase}-correct`} label={t("studio.items.correct")} value={String(d.correct)} onChange={(e) => set({ correct: Number(e.target.value) })}>
          {d.entries.map((_, i) => (
            <option key={i} value={i}>
              {t("studio.items.option", { n: i + 1 })}
            </option>
          ))}
        </SelectField>
      ) : null}
      {d.kind === "fill" ? (
        <>
          <TextField id={`${idBase}-answer`} label={t("studio.items.answer")} value={d.answer} onChange={(e) => set({ answer: e.target.value })} />
          <TextField id={`${idBase}-variants`} label={t("studio.items.variants")} hint={t("studio.items.variantsHint")} value={d.variants} onChange={(e) => set({ variants: e.target.value })} />
        </>
      ) : null}
      <LocFields id={`${idBase}-hint`} label={t("studio.items.hint")} value={d.hint} locales={locales} onChange={(hint) => set({ hint })} />
      <LocFields id={`${idBase}-explanation`} label={t("studio.items.explanation")} value={d.explanation} locales={locales} onChange={(explanation) => set({ explanation })} />
      {error ? <FormError message={t(error)} /> : null}
      <FormButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

// ---- rewording an existing item (its answer key is kept server-side) --------------------------------

function RewordForm({
  idBase,
  item,
  locales,
  busy,
  onCancel,
  onSubmit,
}: {
  idBase: string;
  item: AssessmentItemView;
  locales: string[];
  busy: boolean;
  onCancel: () => void;
  onSubmit: (w: ItemWording) => Promise<boolean>;
}) {
  const { t } = useLocale();
  const [w, setW] = useState<ItemWording>(() => itemWording(item));
  const [error, setError] = useState<MessageKey | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const problem = rewordErrors(w, locales);
    setError(problem);
    if (!problem) await onSubmit(w);
  };
  return (
    <form onSubmit={(e) => void submit(e)} noValidate style={box}>
      <p style={{ margin: 0 }}>{t("studio.items.keyHidden")}</p>
      <LocFields id={`${idBase}-stem`} label={t("studio.items.stem")} value={w.stem} locales={locales} onChange={(stem) => setW({ ...w, stem })} multiline />
      {w.options.map((o, i) => (
        <LocFields
          key={i}
          id={`${idBase}-option-${i}`}
          label={t("studio.items.option", { n: i + 1 })}
          value={o}
          locales={locales}
          onChange={(v) => setW({ ...w, options: w.options.map((x, j) => (j === i ? v : x)) })}
        />
      ))}
      <LocFields id={`${idBase}-hint`} label={t("studio.items.hint")} value={w.hint} locales={locales} onChange={(hint) => setW({ ...w, hint })} />
      <LocFields id={`${idBase}-explanation`} label={t("studio.items.explanation")} value={w.explanation} locales={locales} onChange={(explanation) => setW({ ...w, explanation })} />
      {error ? <FormError message={t(error)} /> : null}
      <FormButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

// ---- diagrams, hints, misconceptions, remediation routes, worked examples ---------------------------

function SimpleForm({
  idBase,
  section,
  initial,
  lesson,
  locales,
  busy,
  onCancel,
  onSubmit,
}: {
  idBase: string;
  section: SimpleSection;
  initial: SimpleDraft;
  lesson: LessonView;
  locales: string[];
  busy: boolean;
  onCancel: () => void;
  onSubmit: (d: SimpleDraft) => Promise<boolean>;
}) {
  const { t } = useLocale();
  const [d, setD] = useState<SimpleDraft>(initial);
  const [error, setError] = useState<MessageKey | null>(null);
  const set = (patch: Partial<SimpleDraft>) => setD((cur) => ({ ...cur, ...patch }));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const problem = simpleDraftErrors(section, d, locales);
    setError(problem);
    if (!problem) await onSubmit(d);
  };
  const f = (k: string) => t(`studio.sections.fields.${k}` as MessageKey);
  return (
    <form onSubmit={(e) => void submit(e)} noValidate style={box}>
      {section === "visual_concepts" ? (
        <>
          <LocFields id={`${idBase}-alt`} label={f("altText")} value={d.a} locales={locales} onChange={(a) => set({ a })} multiline />
          <VisualUpload idBase={`${idBase}-upload`} lesson={lesson} altText={d.a} onUploaded={(id) => set({ key: id })} />
          <TextField id={`${idBase}-asset`} label={f("assetId")} dir="ltr" value={d.key} onChange={(e) => set({ key: e.target.value })} />
          <DiagramPreview assetId={d.key} alt={d.a} locales={locales} />
        </>
      ) : null}
      {section === "hints" ? (
        <>
          <TextField id={`${idBase}-trigger`} label={f("trigger")} hint={t("studio.sections.fields.triggerHint")} dir="ltr" value={d.key} onChange={(e) => set({ key: e.target.value })} />
          <LocFields id={`${idBase}-hint`} label={f("hint")} value={d.a} locales={locales} onChange={(a) => set({ a })} multiline />
        </>
      ) : null}
      {section === "common_misconceptions" ? (
        <>
          <LocFields id={`${idBase}-mis`} label={f("misconception")} value={d.a} locales={locales} onChange={(a) => set({ a })} />
          <LocFields id={`${idBase}-cor`} label={f("correction")} value={d.b} locales={locales} onChange={(b) => set({ b })} />
        </>
      ) : null}
      {section === "adaptive_remediation" ? (
        <>
          <TextField id={`${idBase}-signal`} label={f("signal")} dir="ltr" value={d.key} onChange={(e) => set({ key: e.target.value })} />
          <TextField id={`${idBase}-ref`} label={f("remediationRef")} dir="ltr" value={d.ref} onChange={(e) => set({ ref: e.target.value })} />
        </>
      ) : null}
      {section === "worked_examples" ? (
        <>
          <LocFields id={`${idBase}-prompt`} label={f("prompt")} value={d.a} locales={locales} onChange={(a) => set({ a })} multiline />
          {d.steps.map((s, i) => (
            <LocFields
              key={i}
              id={`${idBase}-step-${i}`}
              label={t("studio.sections.fields.step", { n: i + 1 })}
              value={s}
              locales={locales}
              onChange={(v) => set({ steps: d.steps.map((x, j) => (j === i ? v : x)) })}
            />
          ))}
          <div>
            <Button variant="ghost" label={f("addStep")} onClick={() => set({ steps: [...d.steps, {}] })} />
          </div>
        </>
      ) : null}
      {error ? <FormError message={t(error)} /> : null}
      <FormButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

/** Register a diagram file (scanned server-side) and hand its asset id to the form. */
function VisualUpload({ idBase, lesson, altText, onUploaded }: { idBase: string; lesson: LessonView; altText: Loc; onUploaded: (id: string) => void }) {
  const { t } = useLocale();
  const [file, setFile] = useState<File | null>(null);
  const [origin, setOrigin] = useState<"authored" | "cc0" | "licensed">("authored");
  const [license, setLicense] = useState("Taleem original");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const upload = async () => {
    setMessage(null);
    const kind = file ? mediaKindFor(file.type, "visual") : null;
    if (!file || !kind) return setMessage({ ok: false, text: t("studio.sections.badFile") });
    setBusy(true);
    try {
      const asset = await studioApi.registerMedia({
        kind,
        mime: file.type,
        content_base64: bytesToBase64(await fileBytes(file)),
        origin,
        license: license.trim(),
        alt_text: Object.fromEntries(Object.entries(altText).filter(([, v]) => v.trim() !== "")),
        ...(lesson.curriculum_pack ? { pack: lesson.curriculum_pack } : {}),
      });
      if (asset.scan_status !== "clean") {
        setMessage({ ok: false, text: t("studio.sections.flagged", { reasons: (asset.scan_reasons ?? []).join(", ") }) });
      } else {
        onUploaded(asset.id);
        setMessage({ ok: true, text: t("studio.sections.uploaded", { id: asset.id }) });
      }
    } catch (x) {
      setMessage({ ok: false, text: t("studio.actions.refused", { detail: problemDetail(x) }) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <fieldset style={{ ...box, border: "1px dashed var(--color-focus-ring)" }}>
      <legend>{t("studio.sections.fields.uploadHeading")}</legend>
      <p style={{ margin: 0 }}>{t("studio.sections.fields.uploadIntro")}</p>
      <div style={{ display: "grid", gap: "var(--space-1)" }}>
        <label htmlFor={`${idBase}-file`}>{t("studio.sections.fields.file")}</label>
        <input id={`${idBase}-file`} type="file" accept="image/svg+xml,image/png,image/webp,image/jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </div>
      <SelectField id={`${idBase}-origin`} label={t("studio.sections.fields.origin")} value={origin} onChange={(e) => setOrigin(e.target.value as typeof origin)}>
        {(["authored", "cc0", "licensed"] as const).map((o) => (
          <option key={o} value={o}>
            {t(`studio.sections.fields.origins.${o}`)}
          </option>
        ))}
      </SelectField>
      <TextField id={`${idBase}-license`} label={t("studio.sections.fields.license")} value={license} onChange={(e) => setLicense(e.target.value)} />
      <div aria-live="polite">{message ? message.ok ? <FormNotice message={message.text} /> : <FormError message={message.text} /> : null}</div>
      <div>
        <Button variant="ghost" label={t("studio.sections.fields.upload")} loading={busy} onClick={() => void upload()} />
      </div>
    </fieldset>
  );
}
