"use client";
// Save a whole subject — choose grade / subject packages for offline learning. Each package is
// downloaded, updated, paused/resumed and removed through the curriculum package manager
// (lib/offline/curriculumPackages.ts: signature + content hash + per-item hashes, quota checked
// before the first byte, resumable chunks). The view rules are lib/student/offlineCurriculum.ts
// (pure, tested); this page renders `packagesModel`.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AppShell } from "@/components/student/AppShell";
import { OfflineCapabilities } from "@/components/student/LiveFeatureNotice";
import { Card, EmptyState, ErrorBanner, Skeleton } from "@/components/student/ui";
import { Button } from "@/design-system/Button";
import { ButtonLink } from "@/design-system/ButtonLink";
import { useLocale } from "@/lib/i18n/useLocale";
import type { CurriculumPackageKey, CurriculumPackageSummary, StoredCurriculumPackage } from "@/lib/offline";
import { browserEstimate, requestPersistentStorage } from "@/lib/offline/packages";
import { useLearner } from "@/lib/session/useLearner";
import {
  classifyPackageError,
  curriculumHttp,
  fitsOnPhone,
  gradeNumber,
  PACKAGE_FAILURE_COPY,
  packagesModel,
  preferLite,
  type Activity,
  type PackageRow,
} from "@/lib/student/offlineCurriculum";
import { formatBytes } from "@/lib/student/offlineLibrary";
import { getOfflineClient } from "@/lib/student/offlineClient";

type IndexState = { status: "pending" } | { status: "ok"; packages: CurriculumPackageSummary[] } | { status: "error"; error: unknown };

function PackageCard({
  row,
  free,
  lite,
  onLite,
  onSave,
  onPause,
  onRemove,
}: {
  row: PackageRow;
  free: number | null;
  lite: boolean;
  onLite: (lite: boolean) => void;
  onSave: () => void;
  onPause: () => void;
  onRemove: () => void;
}) {
  const { t, locale, formatPercent, formatNumber } = useLocale();
  const s = row.status;
  const subject = row.subjectTitle[locale] ?? row.subjectTitle.en ?? row.key.subject;
  const installed = s.kind === "installed" || (s.kind === "failed" && s.installed);
  const need = lite ? row.liteBytes : row.totalBytes;
  const fits = installed ? true : fitsOnPhone(need, free);
  const liteId = `lite-${row.id.replace(/[^A-Za-z0-9_-]/g, "-")}`;
  return (
    <Card>
      <div style={{ display: "grid", gap: "var(--space-2)" }}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "var(--space-2)" }}>
          <h3 style={{ margin: 0, fontSize: "var(--font-size-body-min-urdu)" }}>{subject}</h3>
          {installed ? (
            <span style={{ color: "var(--color-brand)" }}>
              <span aria-hidden="true">✓ </span>
              {s.kind === "installed" && s.lite ? t("offlinePackages.savedLite") : t("offlinePackages.saved")}
            </span>
          ) : null}
        </div>
        <span style={{ fontSize: "var(--font-size-body-min)" }}>
          {t("offlinePackages.lessons", { count: formatNumber(row.lessonCount) })}
          {" · "}
          {t("offlinePackages.size", { size: formatBytes(row.totalBytes, locale) })}
          {row.audioBytes > 0 ? ` · ${t("offlinePackages.sizeLite", { size: formatBytes(row.liteBytes, locale) })}` : ""}
        </span>

        {!installed && row.audioBytes > 0 && s.kind !== "downloading" ? (
          <label htmlFor={liteId} style={{ display: "flex", gap: "var(--space-2)", alignItems: "center" }}>
            <input id={liteId} type="checkbox" checked={lite} onChange={(e) => onLite(e.target.checked)} />
            {t("offlinePackages.lite")}
          </label>
        ) : null}

        {s.kind === "downloading" ? (
          <div style={{ display: "grid", gap: "var(--space-1)" }}>
            <progress value={s.fraction} max={1} aria-label={t("offlinePackages.savingLabel", { subject })} style={{ width: "100%" }} />
            <span>{t("offlinePackages.saving", { value: formatPercent(s.fraction) })}</span>
          </div>
        ) : null}
        {s.kind === "interrupted" ? <p style={{ margin: 0 }}>{t("offlinePackages.interrupted")}</p> : null}
        {s.kind === "failed" ? <ErrorBanner message={t(PACKAGE_FAILURE_COPY[s.reason])} /> : null}
        {s.kind === "installed" && s.updateAvailable ? <p style={{ margin: 0 }}>{t("offlinePackages.updateAvailable")}</p> : null}
        {fits === false && !installed ? <p style={{ margin: 0 }}>{t("offlinePackages.tooBig")}</p> : null}

        <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
          {s.kind === "available" ? <Button variant="brand" label={t("offlinePackages.save")} onClick={onSave} disabled={fits === false} /> : null}
          {s.kind === "downloading" ? <Button variant="ghost" label={t("offlinePackages.pause")} onClick={onPause} /> : null}
          {s.kind === "interrupted" || (s.kind === "failed" && !installed) ? (
            <Button variant="primary" label={t("offlinePackages.resume")} onClick={onSave} />
          ) : null}
          {(s.kind === "installed" && s.updateAvailable) || (s.kind === "failed" && installed) ? (
            <Button variant="primary" label={t("offlinePackages.update")} onClick={onSave} />
          ) : null}
          {installed || s.kind === "interrupted" ? <Button variant="ghost" label={t("offlinePackages.remove")} onClick={onRemove} /> : null}
        </div>
      </div>
    </Card>
  );
}

export default function OfflinePackagesPage() {
  const { band } = useLearner();
  const { t, locale } = useLocale();
  const manager = useMemo(() => (typeof window === "undefined" ? null : getOfflineClient().curriculum), []);
  const [index, setIndex] = useState<IndexState>({ status: "pending" });
  const [installed, setInstalled] = useState<StoredCurriculumPackage[]>([]);
  const [activity, setActivity] = useState<Record<string, Activity>>({});
  const [liteChoice, setLiteChoice] = useState<Record<string, boolean>>({});
  const [grade, setGrade] = useState<string>("");
  const [free, setFree] = useState<number | null>(null);
  const [notice, setNotice] = useState("");
  const aborts = useRef(new Map<string, AbortController>());
  const defaultLite = useMemo(() => preferLite(), []);

  const refreshLocal = useCallback(async () => {
    if (!manager) return;
    setInstalled(await manager.installed());
    const est = await browserEstimate();
    setFree(est.quota > 0 ? Math.max(0, est.quota - est.usage) : null);
  }, [manager]);

  const load = useCallback(async () => {
    setIndex({ status: "pending" });
    await refreshLocal();
    try {
      setIndex({ status: "ok", packages: (await curriculumHttp.index()).packages });
    } catch (error) {
      setIndex({ status: "error", error });
    }
  }, [refreshLocal]);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async (row: PackageRow) => {
    if (!manager) return;
    setNotice("");
    const controller = new AbortController();
    aborts.current.set(row.id, controller);
    setActivity((a) => ({ ...a, [row.id]: { kind: "downloading", fraction: 0 } }));
    try {
      void requestPersistentStorage();
      await manager.install(row.key, {
        lite: liteChoice[row.id] ?? defaultLite,
        signal: controller.signal,
        onProgress: (p) => setActivity((a) => ({ ...a, [row.id]: { kind: "downloading", fraction: p.fraction } })),
      });
      setActivity((a) => ({ ...a, [row.id]: { kind: "idle" } }));
    } catch (error) {
      setActivity((a) => ({ ...a, [row.id]: { kind: "failed", reason: classifyPackageError(error) } }));
    } finally {
      aborts.current.delete(row.id);
      await refreshLocal();
    }
  };

  const remove = async (key: CurriculumPackageKey, id: string) => {
    if (!manager) return;
    aborts.current.get(id)?.abort();
    await manager.evict(key);
    setActivity((a) => ({ ...a, [id]: { kind: "idle" } }));
    setNotice(t("offlinePackages.removed"));
    await refreshLocal();
  };

  const model = packagesModel({
    index: index.status === "ok" ? index.packages : [],
    installed,
    activity,
    locale,
  });
  const grades = model.grades.map((g) => g.grade);
  const shown = grade ? model.grades.filter((g) => g.grade === grade) : model.grades;
  const gradeName = (g: string) => {
    if (/^kg$/i.test(g)) return t("offlinePackages.gradeKg");
    const n = gradeNumber(g);
    return n !== null ? t("offlinePackages.grade", { grade: String(n) }) : t("offlinePackages.gradeOther", { grade: g });
  };

  return (
    <AppShell title={t("offlinePackages.title")} band={band}>
      <p style={{ margin: 0 }}>{t("offlinePackages.intro")}</p>
      <ButtonLink href="/student/offline" variant="ghost" label={t("offlinePackages.back")} />
      <div aria-live="polite" style={{ display: "grid", gap: "var(--space-4)" }}>
        {notice ? <p role="status" style={{ margin: 0 }}>{notice}</p> : null}
        {index.status === "pending" ? <Skeleton lines={4} label={t("offlinePackages.loading")} /> : null}
        {index.status === "error" ? (
          <p style={{ margin: 0 }}>
            {classifyPackageError(index.error) === "offline" ? t("offlinePackages.listUnavailable") : t("offlinePackages.failed.error")}
          </p>
        ) : null}
        {index.status === "ok" && model.grades.length === 0 && installed.length === 0 ? (
          <EmptyState title={t("offlinePackages.nothingTitle")} body={t("offlinePackages.nothingBody")} />
        ) : null}
        {index.status !== "pending" ? (
          <p style={{ margin: 0, fontSize: "var(--font-size-body-min)" }}>
            {t("offlinePackages.storageUsed", { size: formatBytes(model.installedBytes, locale) })}
            {free !== null ? ` ${t("offlinePackages.storageFree", { size: formatBytes(free, locale) })}` : ""}
          </p>
        ) : null}
        {defaultLite ? <p style={{ margin: 0 }}>{t("offlinePackages.liteHint")}</p> : null}
        {grades.length > 1 ? (
          <label htmlFor="package-grade" style={{ display: "grid", gap: "var(--space-1)", maxWidth: "20rem" }}>
            {t("offlinePackages.chooseGrade")}
            <select id="package-grade" value={grade} onChange={(e) => setGrade(e.target.value)}>
              <option value="">{t("offlinePackages.allGrades")}</option>
              {grades.map((g) => (
                <option key={g} value={g}>
                  {gradeName(g)}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {shown.map((group) => (
          <section key={group.grade} aria-labelledby={`grade-${group.grade}`} style={{ display: "grid", gap: "var(--space-3)" }}>
            <h2 id={`grade-${group.grade}`} style={{ margin: 0 }}>
              {gradeName(group.grade)}
            </h2>
            {group.rows.map((row) => (
              <PackageCard
                key={row.id}
                row={row}
                free={free}
                lite={liteChoice[row.id] ?? defaultLite}
                onLite={(value) => setLiteChoice((c) => ({ ...c, [row.id]: value }))}
                onSave={() => void save(row)}
                onPause={() => aborts.current.get(row.id)?.abort()}
                onRemove={() => void remove(row.key, row.id)}
              />
            ))}
          </section>
        ))}
        {model.orphans.length > 0 ? (
          <section aria-labelledby="orphan-packages" style={{ display: "grid", gap: "var(--space-2)" }}>
            <h2 id="orphan-packages" style={{ margin: 0 }}>
              {t("offlinePackages.orphanTitle")}
            </h2>
            {model.orphans.map((rec) => (
              <Card key={rec.package_id}>
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "var(--space-2)" }}>
                  <span>
                    {gradeName(rec.grade)} · {rec.subject_title?.[locale] ?? rec.subject_title?.en ?? rec.subject}
                  </span>
                  <Button
                    variant="ghost"
                    label={t("offlinePackages.remove")}
                    onClick={() => void remove({ pack: rec.pack, grade: rec.grade, subject: rec.subject, locale: rec.locale }, rec.package_id)}
                  />
                </div>
              </Card>
            ))}
          </section>
        ) : null}
        <OfflineCapabilities />
      </div>
    </AppShell>
  );
}
