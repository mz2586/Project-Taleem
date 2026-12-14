import { describe, expect, it } from "vitest";

import { SUPPORTED_LOCALES } from "../../i18n/config";
import { translate } from "../../i18n/translate";
import type { MessageKey } from "../../i18n/messages";
import {
  ADMIN_MANAGED_ROLES,
  EMPTY_FILTERS,
  adminErrorKey,
  adminMayManage,
  auditQuery,
  coverageKey,
  coverageState,
  detailText,
  epochToLocal,
  filterError,
  localToEpoch,
  shiftWindow,
  staffStatusKey,
} from "../console";
import { parseAdminToken } from "../session";

function jwt(claims: Record<string, unknown>): string {
  const enc = (v: unknown) => Buffer.from(JSON.stringify(v)).toString("base64url");
  return `${enc({ alg: "none" })}.${enc(claims)}.sig`;
}

describe("admin session token", () => {
  it("adopts only a platform_admin token, for display", () => {
    expect(parseAdminToken(jwt({ sub: "stf_1", role: "platform_admin", exp: 200 }), 100)).toEqual({
      ok: true,
      actor: { subject: "stf_1", expiresAt: 200 },
    });
    for (const role of ["safeguarding_lead", "subject_author", "system", "guardian", "student"]) {
      expect(parseAdminToken(jwt({ sub: "x", role, exp: 200 }), 100)).toEqual({ ok: false, reason: "not-admin" });
    }
    expect(parseAdminToken(jwt({ sub: "stf_1", role: "platform_admin", exp: 50 }), 100)).toEqual({ ok: false, reason: "expired" });
    expect(parseAdminToken("nope", 100)).toEqual({ ok: false, reason: "malformed" });
  });
});

describe("staff roles an admin manages", () => {
  it("is the Studio role set — never a safeguarding lead or another admin", () => {
    expect(ADMIN_MANAGED_ROLES).toHaveLength(7);
    expect(adminMayManage("subject_author")).toBe(true);
    expect(adminMayManage("safeguarding_lead")).toBe(false);
    expect(adminMayManage("platform_admin")).toBe(false);
  });
});

describe("audit filters", () => {
  it("leaves empty filters out and always sends a limit", () => {
    expect(auditQuery(EMPTY_FILTERS, null)).toBe("limit=50");
  });

  it("encodes refs, action, time range (to inclusive to the minute) and cursor", () => {
    const from = "2026-12-01T09:00";
    const to = "2026-12-01T10:30";
    const q = new URLSearchParams(
      auditQuery({ actor: " stf_a ", action: "staff.created", subject: "", from, to }, "abc", 20),
    );
    expect(q.get("actor")).toBe("stf_a");
    expect(q.get("action")).toBe("staff.created");
    expect(q.has("subject")).toBe(false);
    expect(Number(q.get("from"))).toBe(localToEpoch(from));
    expect(Number(q.get("to"))).toBe((localToEpoch(to) ?? 0) + 59);
    expect(q.get("cursor")).toBe("abc");
    expect(q.get("limit")).toBe("20");
  });

  it("refuses a range that ends before it starts", () => {
    expect(filterError({ ...EMPTY_FILTERS, from: "2026-12-02T00:00", to: "2026-12-01T00:00" })).toBe("admin.audit.rangeError");
    expect(filterError({ ...EMPTY_FILTERS, from: "2026-12-01T00:00", to: "2026-12-02T00:00" })).toBeNull();
  });

  it("round-trips datetime-local values", () => {
    const epoch = localToEpoch("2026-12-14T08:15");
    expect(epoch).not.toBeNull();
    expect(epochToLocal(epoch ?? 0)).toBe("2026-12-14T08:15");
    expect(localToEpoch("")).toBeNull();
    expect(localToEpoch("not a date")).toBeNull();
  });

  it("renders detail as stable key=value text", () => {
    expect(detailText({ role: "subject_author", count: 2 })).toBe('count=2, role="subject_author"');
    expect(detailText({})).toBe("");
  });
});

describe("on-call", () => {
  it("summarises coverage", () => {
    expect(coverageState({ primary: true, backup: false })).toBe("covered");
    expect(coverageState({ primary: false, backup: true })).toBe("backupOnly");
    expect(coverageState({ primary: false, backup: false })).toBe("uncovered");
  });

  it("checks a shift window before sending it", () => {
    expect(shiftWindow("", "2026-12-14T10:00")).toBe("admin.onCall.windowRequired");
    expect(shiftWindow("2026-12-14T10:00", "2026-12-14T09:00")).toBe("admin.onCall.windowOrder");
    const ok = shiftWindow("2026-12-14T09:00", "2026-12-14T17:00");
    expect(typeof ok).toBe("object");
    if (typeof ok === "object") expect(ok.endsAt - ok.startsAt).toBe(8 * 3600);
  });
});

describe("errors", () => {
  it("maps server problems to admin copy, including a suspended admin", () => {
    expect(adminErrorKey({ status: 0 })).toBe("admin.errors.offline");
    expect(adminErrorKey({ status: 403, problem: { code: "STAFF_INACTIVE" } })).toBe("admin.errors.inactive");
    expect(adminErrorKey({ status: 403, problem: { code: "FORBIDDEN" } })).toBe("admin.errors.denied");
    expect(adminErrorKey({ status: 404 })).toBe("admin.errors.notFound");
    expect(adminErrorKey({ status: 409 })).toBe("admin.errors.conflict");
    expect(adminErrorKey({ status: 422 })).toBe("admin.errors.invalid");
    expect(adminErrorKey(new Error("x"))).toBe("admin.errors.generic");
  });
});

describe("admin copy", () => {
  it("resolves every dynamic key in every locale", () => {
    const keys: MessageKey[] = [
      coverageKey("covered"),
      coverageKey("backupOnly"),
      coverageKey("uncovered"),
      staffStatusKey("active"),
      staffStatusKey("locked"),
      staffStatusKey("suspended"),
      ...ADMIN_MANAGED_ROLES.map((r) => `admin.staff.roles.${r}` as MessageKey),
      "admin.staff.roles.safeguarding_lead",
      "admin.staff.roles.platform_admin",
      "admin.onCall.tier.primary",
      "admin.onCall.tier.backup",
    ];
    for (const locale of SUPPORTED_LOCALES) {
      for (const key of keys) {
        const text = translate(locale, key);
        expect(text, `${locale}:${key}`).not.toBe(key);
        expect(text.length).toBeGreaterThan(0);
      }
    }
  });
});
