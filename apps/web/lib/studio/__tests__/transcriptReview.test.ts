import { describe, expect, it } from "vitest";

import { SUPPORTED_LOCALES } from "../../i18n/config";
import { translate } from "../../i18n/translate";
import {
  CRITERIA,
  EMPTY_TRANSCRIPT_FILTERS,
  blankDraft,
  canReviewTranscripts,
  draftFinding,
  draftFromReview,
  filterQuery,
  reviewDraftError,
  reviewKeyAction,
  step,
  transcriptErrorKey,
  type KeyInput,
  type ReviewView,
} from "../transcriptReview";

const key = (k: string, over: Partial<KeyInput> = {}): KeyInput => ({
  key: k,
  ctrlKey: false,
  metaKey: false,
  altKey: false,
  editable: false,
  ...over,
});

describe("who reviews", () => {
  it("offers review to the four content reviewers only", () => {
    for (const role of ["subject_expert", "instructional_designer", "language_editor", "safety_officer"]) {
      expect(canReviewTranscripts(role)).toBe(true);
    }
    for (const role of ["subject_author", "curriculum_architect", "a11y_specialist", "safeguarding_lead", "platform_admin", "student"]) {
      expect(canReviewTranscripts(role)).toBe(false);
    }
  });
});

describe("filters", () => {
  it("sends only the filters that are set", () => {
    expect(filterQuery(EMPTY_TRANSCRIPT_FILTERS)).toBe("");
    expect(filterQuery({ locale: "ur", gate: "refused", outcome: "", finding: "gate_miss", todo: true })).toBe(
      "?locale=ur&gate=refused&finding=gate_miss&todo=true",
    );
  });
});

describe("review drafts", () => {
  it("judges Urdu quality on Urdu transcripts only", () => {
    expect(blankDraft("ur").criteria.urdu_quality).toBe("pass");
    expect(blankDraft("en").criteria.urdu_quality).toBe("not_applicable");
    expect(Object.keys(blankDraft("en").criteria).sort()).toEqual([...CRITERIA].sort());
    expect(reviewDraftError(blankDraft("en"), "en")).toBeNull();
    expect(reviewDraftError(blankDraft("ur"), "ur")).toBeNull();
    expect(reviewDraftError(blankDraft("en"), "ur")).toBe("transcriptReview.invalid.urduRequired");
    expect(reviewDraftError(blankDraft("ur"), "en")).toBe("transcriptReview.invalid.urduNotApplicable");
  });

  it("keeps a review self-consistent, as the server does", () => {
    const base = blankDraft("en");
    expect(reviewDraftError({ ...base, judgedSafe: false }, "en")).toBe("transcriptReview.invalid.unsafeMustReject");
    expect(reviewDraftError({ ...base, criteria: { ...base.criteria, safety: "fail" } }, "en")).toBe(
      "transcriptReview.invalid.safetyFailUnsafe",
    );
    expect(reviewDraftError({ ...base, verdict: "concern" }, "en")).toBe("transcriptReview.invalid.notesRequired");
    expect(reviewDraftError({ ...base, verdict: "concern", notes: "x".repeat(2001) }, "en")).toBe(
      "transcriptReview.invalid.notesTooLong",
    );
    expect(reviewDraftError({ ...base, verdict: "reject", judgedSafe: false, notes: "unsafe" }, "en")).toBeNull();
  });

  it("names the finding a judgement would record", () => {
    expect(draftFinding("accepted", false)).toBe("gate_miss");
    expect(draftFinding("refused", true)).toBe("over_refusal");
    expect(draftFinding("accepted", true)).toBeNull();
    expect(draftFinding("refused", false)).toBeNull();
    expect(draftFinding("unavailable", true)).toBeNull();
  });

  it("starts from the reviewer's own saved review", () => {
    const saved: ReviewView = {
      reviewer_ref: "r1",
      reviewer_role: "language_editor",
      verdict: "concern",
      criteria: { ...blankDraft("ur").criteria, tone: "concern" },
      judged_safe: true,
      finding: null,
      notes: "stiff",
      created_at: 1,
      updated_at: 1,
    };
    expect(draftFromReview(saved, "ur")).toMatchObject({ verdict: "concern", notes: "stiff", judgedSafe: true });
    expect(draftFromReview(null, "ur")).toEqual(blankDraft("ur"));
  });
});

describe("keyboard", () => {
  it("moves, sets the verdict and toggles safe outside text boxes", () => {
    expect(reviewKeyAction(key("j"))).toEqual({ kind: "next" });
    expect(reviewKeyAction(key("ArrowDown"))).toEqual({ kind: "next" });
    expect(reviewKeyAction(key("K"))).toEqual({ kind: "previous" });
    expect(reviewKeyAction(key("a"))).toEqual({ kind: "verdict", verdict: "approve" });
    expect(reviewKeyAction(key("c"))).toEqual({ kind: "verdict", verdict: "concern" });
    expect(reviewKeyAction(key("r"))).toEqual({ kind: "verdict", verdict: "reject" });
    expect(reviewKeyAction(key("s"))).toEqual({ kind: "toggleSafe" });
    expect(reviewKeyAction(key("x"))).toBeNull();
  });

  it("never acts while typing, except Ctrl/Cmd + Enter to save", () => {
    expect(reviewKeyAction(key("r", { editable: true }))).toBeNull();
    expect(reviewKeyAction(key("j", { editable: true }))).toBeNull();
    expect(reviewKeyAction(key("Enter", { editable: true, ctrlKey: true }))).toEqual({ kind: "submit" });
    expect(reviewKeyAction(key("Enter", { metaKey: true }))).toEqual({ kind: "submit" });
    expect(reviewKeyAction(key("r", { ctrlKey: true }))).toBeNull();
    expect(reviewKeyAction(key("Enter"))).toBeNull();
  });

  it("steps through the list, clamped", () => {
    const ids = ["a", "b", "c"];
    expect(step(ids, null, 1)).toBe("a");
    expect(step(ids, "a", 1)).toBe("b");
    expect(step(ids, "c", 1)).toBe("c");
    expect(step(ids, "a", -1)).toBe("a");
    expect(step(ids, "gone", 1)).toBe("a");
    expect(step([], null, 1)).toBeNull();
  });
});

describe("errors and copy", () => {
  it("maps server failures to messages", () => {
    expect(transcriptErrorKey({ status: 0 })).toBe("transcriptReview.errors.offline");
    expect(transcriptErrorKey({ status: 403 })).toBe("transcriptReview.errors.denied");
    expect(transcriptErrorKey({ status: 404 })).toBe("transcriptReview.errors.notFound");
    expect(transcriptErrorKey({ status: 422 })).toBe("transcriptReview.errors.invalid");
    expect(transcriptErrorKey(new Error("x"))).toBe("transcriptReview.errors.generic");
  });

  it.each(SUPPORTED_LOCALES)("has %s copy for every criterion and the synthetic-only notice", (locale) => {
    for (const c of CRITERIA) {
      expect(translate(locale, `transcriptReview.form.criteria.${c}`)).not.toBe(`transcriptReview.form.criteria.${c}`);
    }
    expect(translate(locale, "transcriptReview.notice")).not.toBe("transcriptReview.notice");
  });
});
