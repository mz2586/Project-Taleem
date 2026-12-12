// Shared inputs for the draft editors: one text field per lesson locale (each with its own lang and
// dir, so Urdu is typed right-to-left in an English interface and vice versa), and a guarded save
// helper that turns a stale ETag into the "reload" state instead of overwriting someone's work.
import { TextField } from "@/components/form";
import { directionOf } from "@/lib/i18n/config";
import { useLocale } from "@/lib/i18n/useLocale";
import { ApiError } from "@/lib/student/types";

import { TextAreaField } from "./controls";

export type Loc = Record<string, string>;

export function LocFields({
  id,
  label,
  value,
  locales,
  onChange,
  multiline = false,
}: {
  id: string;
  label: string;
  value: Loc;
  locales: string[];
  onChange: (next: Loc) => void;
  multiline?: boolean;
}) {
  const { t } = useLocale();
  return (
    <>
      {locales.map((locale) => {
        const common = {
          id: `${id}-${locale}`,
          label: t("studio.sections.inLocale", { field: label, locale }),
          lang: locale,
          dir: directionOf(locale),
          value: value[locale] ?? "",
        };
        return multiline ? (
          <TextAreaField key={locale} {...common} rows={2} onChange={(e) => onChange({ ...value, [locale]: e.target.value })} />
        ) : (
          <TextField key={locale} {...common} onChange={(e) => onChange({ ...value, [locale]: e.target.value })} />
        );
      })}
    </>
  );
}

/** How a save ended: saved, a stale draft (someone saved first), or the server's reason. */
export type SaveOutcome<T> = { kind: "ok"; value: T } | { kind: "stale" } | { kind: "refused"; detail: string };

/** The server's reason for refusing, for display. */
export function problemDetail(x: unknown): string {
  return x instanceof ApiError ? String(x.problem.detail ?? x.message) : String(x);
}

export async function guardedSave<T>(fn: () => Promise<T>): Promise<SaveOutcome<T>> {
  try {
    return { kind: "ok", value: await fn() };
  } catch (x) {
    if (x instanceof ApiError && (x.status === 412 || x.status === 409 || x.status === 428)) return { kind: "stale" };
    return { kind: "refused", detail: problemDetail(x) };
  }
}

/** The bytes of a chosen file. */
export async function fileBytes(file: File): Promise<Uint8Array> {
  return new Uint8Array(await file.arrayBuffer());
}
