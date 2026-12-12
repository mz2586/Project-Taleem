// The package chooser's view model, error copy, request paths, and the unit-check "answer or queue".
import { describe, expect, it } from "vitest";

import { MemoryStore } from "@/lib/offline/kv";
import { IntegrityError, QuotaExceededError, SignatureError } from "@/lib/offline/packages";
import { DownloadAbortedError } from "@/lib/offline/curriculumPackages";
import { ReplayQueue } from "@/lib/offline/replayQueue";
import type { CurriculumPackageSummary, StoredCurriculumPackage } from "@/lib/offline/curriculumTypes";

import { en } from "../../i18n/messages/en";
import { ur } from "../../i18n/messages/ur";
import {
  classifyPackageError,
  gradeOrder,
  manifestPath,
  mediaChunkPath,
  packagesModel,
  PACKAGE_FAILURE_COPY,
  preferLite,
} from "../offlineCurriculum";
import { answerOrQueue, finishOrQueue } from "../offlineUnitCheck";

const totals = { lesson_count: 2, media_count: 1, lesson_bytes: 10, visual_bytes: 5, audio_bytes: 20, media_bytes: 25, total_bytes: 35, lite_bytes: 15 };

function summary(grade: string, subject: string, locale = "ur", hash = "h"): CurriculumPackageSummary {
  return { pack: "PK-NCP", grade, subject, locale, package_id: `cpkg/PK-NCP/${grade}/${subject}/${locale}`, content_hash: hash, release: 1, totals, subject_title: { en: subject, ur: subject } };
}

function record(grade: string, subject: string, extra: Partial<StoredCurriculumPackage> = {}): StoredCurriculumPackage {
  return {
    pack: "PK-NCP",
    grade,
    subject,
    locale: "ur",
    package_id: `cpkg/PK-NCP/${grade}/${subject}/ur`,
    state: "ready",
    release: 1,
    content_hash: "h",
    target_release: 1,
    target_hash: "h",
    lite: false,
    lessons: [],
    media: [],
    total_bytes: 35,
    installed_at: 1,
    last_used_at: 1,
    ...extra,
  };
}

describe("package chooser model", () => {
  it("groups by grade (KG first, numeric order) and filters to the learner's locale", () => {
    const m = packagesModel({
      index: [summary("G10", "math"), summary("G2", "urdu"), summary("KG", "math"), summary("G2", "math"), summary("G2", "math", "en")],
      installed: [],
      activity: {},
      locale: "ur",
    });
    expect(m.grades.map((g) => g.grade)).toEqual(["KG", "G2", "G10"]);
    expect(m.grades[1]!.rows.map((r) => r.key.subject)).toEqual(["math", "urdu"]);
    expect(m.grades.flatMap((g) => g.rows).every((r) => r.key.locale === "ur")).toBe(true);
    expect(gradeOrder("G9")).toBeLessThan(gradeOrder("G10"));
  });

  it("derives each row's state: available, installed, update, interrupted, downloading, failed, orphan", () => {
    const m = packagesModel({
      index: [summary("G1", "a"), summary("G1", "b", "ur", "new"), summary("G1", "c"), summary("G1", "d"), summary("G1", "e")],
      installed: [record("G1", "b"), record("G1", "c", { state: "downloading" }), record("G1", "e"), record("G9", "gone")],
      activity: {
        "PK-NCP/G1/d/ur": { kind: "downloading", fraction: 0.5 },
        "PK-NCP/G1/e/ur": { kind: "failed", reason: "integrity" },
      },
      locale: "ur",
    });
    const status = Object.fromEntries(m.grades[0]!.rows.map((r) => [r.key.subject, r.status]));
    expect(status.a).toEqual({ kind: "available" });
    expect(status.b).toEqual({ kind: "installed", updateAvailable: true, lite: false });
    expect(status.c).toEqual({ kind: "interrupted" });
    expect(status.d).toEqual({ kind: "downloading", fraction: 0.5 });
    expect(status.e).toEqual({ kind: "failed", reason: "integrity", installed: true });
    expect(m.orphans.map((o) => o.subject)).toEqual(["gone"]);
    expect(m.installedBytes).toBe(35 * 3);
  });

  it("classifies failures and every failure has en + ur copy", () => {
    expect(classifyPackageError(new SignatureError("p", "k"))).toBe("signature");
    expect(classifyPackageError(new IntegrityError("p"))).toBe("integrity");
    expect(classifyPackageError(new QuotaExceededError(10, 1))).toBe("storage");
    expect(classifyPackageError(new DownloadAbortedError())).toBe("paused");
    expect(classifyPackageError({ status: 0 })).toBe("offline");
    expect(classifyPackageError({ status: 404 })).toBe("gone");
    for (const reason of Object.keys(PACKAGE_FAILURE_COPY) as Array<keyof typeof PACKAGE_FAILURE_COPY>) {
      expect(en.offlinePackages.failed[reason]).toBeTruthy();
      expect(ur.offlinePackages.failed[reason]).toBeTruthy();
      expect(ur.offlinePackages.failed[reason]).not.toBe(en.offlinePackages.failed[reason]);
    }
  });

  it("builds encoded request paths; since only when known; Save-Data prefers lite", () => {
    expect(manifestPath({ pack: "PK-NCP", grade: "G4", subject: "math", locale: "ur" })).toBe("/v1/offline/curriculum/PK-NCP/G4/math/ur");
    expect(manifestPath({ pack: "PK-NCP", grade: "G4", subject: "math", locale: "ur" }, 3)).toBe("/v1/offline/curriculum/PK-NCP/G4/math/ur?since=3");
    expect(mediaChunkPath("a/b", 0, 10)).toBe("/v1/offline/curriculum/media/a%2Fb?offset=0&length=10");
    expect(preferLite({ connection: { saveData: true } })).toBe(true);
    expect(preferLite({})).toBe(false);
  });
});

describe("unit check: answer online, or queue when the network is gone", () => {
  const target = { studentRef: "stu-1", unitKey: "u1", sittingId: "s1" };

  it("sends online when it can", async () => {
    const q = new ReplayQueue(new MemoryStore());
    const out = await answerOrQueue(q, { ...target, itemRef: "i1", answer: { option: 1 } }, async () => ({ recorded: true }));
    expect(out).toEqual({ sent: true, result: { recorded: true } });
    expect(await q.all()).toEqual([]);
  });

  it("queues on a network failure, then keeps later answers and the finish behind it", async () => {
    const q = new ReplayQueue(new MemoryStore());
    const offline = async () => {
      throw Object.assign(new Error("offline"), { status: 0 });
    };
    expect(await answerOrQueue(q, { ...target, itemRef: "i1", answer: { option: 1 } }, offline)).toEqual({ sent: false, queued: true, duplicate: false });
    let called = false;
    const online = async () => {
      called = true;
      return {};
    };
    // Online again, but the sitting has queued work: queue behind it, keeping the order.
    await answerOrQueue(q, { ...target, itemRef: "i2", answer: { option: 0 } }, online);
    await finishOrQueue(q, target, online);
    expect(called).toBe(false);
    expect((await q.all()).map((e) => e.kind)).toEqual(["unit_check.answer", "unit_check.answer", "unit_check.finish"]);
  });

  it("rethrows the server's own answer (a conflict is not queued)", async () => {
    const q = new ReplayQueue(new MemoryStore());
    const expired = async () => {
      throw Object.assign(new Error("expired"), { status: 409 });
    };
    await expect(answerOrQueue(q, { ...target, itemRef: "i1", answer: { option: 1 } }, expired)).rejects.toMatchObject({ status: 409 });
    expect(await q.all()).toEqual([]);
  });
});
