import { describe, expect, it } from "vitest";

import { checkBasicAuth, constantTimeEqual, MIN_PASSWORD_LENGTH } from "@/lib/basic-auth";
import { buildCsp } from "@/lib/csp";
import { longDate, minutesLeft, percent, plural, score, sectionOf } from "@/lib/format";
import { sectionNames, shortRef } from "@/config/site";

const PASSWORD = "correct-horse-battery";
const header = (user: string, password: string) => `Basic ${btoa(`${user}:${password}`)}`;

describe("checkBasicAuth", () => {
  it("allows the right credentials and nothing else", () => {
    expect(checkBasicAuth(header("owner", PASSWORD), "owner", PASSWORD)).toBe("allowed");
    expect(checkBasicAuth(header("owner", "wrong-password-x"), "owner", PASSWORD)).toBe("denied");
    expect(checkBasicAuth(header("someone", PASSWORD), "owner", PASSWORD)).toBe("denied");
    expect(checkBasicAuth(null, "owner", PASSWORD)).toBe("denied");
    expect(checkBasicAuth("Bearer abc", "owner", PASSWORD)).toBe("denied");
    expect(checkBasicAuth("Basic !!!", "owner", PASSWORD)).toBe("denied");
    expect(checkBasicAuth(`Basic ${btoa("no-colon")}`, "owner", PASSWORD)).toBe("denied");
  });

  it("keeps the desk closed when credentials are missing or weak", () => {
    expect(checkBasicAuth(header("owner", PASSWORD), undefined, PASSWORD)).toBe("disabled");
    expect(checkBasicAuth(header("owner", PASSWORD), "owner", undefined)).toBe("disabled");
    const short = "x".repeat(MIN_PASSWORD_LENGTH - 1);
    expect(checkBasicAuth(header("owner", short), "owner", short)).toBe("disabled");
  });

  it("allows a colon inside the password", () => {
    expect(checkBasicAuth(header("owner", "pass:word:12345"), "owner", "pass:word:12345")).toBe("allowed");
  });

  it("compares strings of different lengths safely", () => {
    expect(constantTimeEqual("abc", "abc")).toBe(true);
    expect(constantTimeEqual("abc", "abcd")).toBe(false);
    expect(constantTimeEqual("", "a")).toBe(false);
  });
});

describe("buildCsp", () => {
  const base = { nonce: "bm9uY2U=", apiUrl: "https://marginalia-api.hf.space/", dev: false, https: true };

  it("allows scripts only with the nonce and fetches only to the API", () => {
    const csp = buildCsp(base);
    expect(csp).toContain("script-src 'self' 'nonce-bm9uY2U=' 'strict-dynamic'");
    expect(csp).toContain("connect-src 'self' https://marginalia-api.hf.space;");
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
    expect(csp).not.toContain("unsafe-eval");
    expect(csp.endsWith("upgrade-insecure-requests")).toBe(true);
  });

  it("loosens only what next dev needs, and never upgrades plain-http local runs", () => {
    const csp = buildCsp({ ...base, apiUrl: "http://localhost:8000", dev: true, https: false });
    expect(csp).toContain("'unsafe-eval'");
    expect(csp).toContain("connect-src 'self' http://localhost:8000 ws:");
    expect(csp).not.toContain("upgrade-insecure-requests");
  });
});

describe("format", () => {
  it("counts down honestly", () => {
    const now = Date.parse("2026-12-13T10:00:00Z");
    expect(minutesLeft("2026-12-13T10:58:30Z", now)).toBe("58 minutes");
    expect(minutesLeft("2026-12-13T10:01:10Z", now)).toBe("1 minute");
    expect(minutesLeft("2026-12-13T10:00:30Z", now)).toBe("under a minute");
    expect(minutesLeft("2026-12-13T09:59:00Z", now)).toBe("under a minute");
  });

  it("formats shares and scores, with a dash for missing values", () => {
    expect(percent(0.9737)).toBe("97.4%");
    expect(percent(1)).toBe("100%");
    expect(percent(0.9)).toBe("90%");
    expect(percent(null)).toBe("–");
    expect(score(0.64312)).toBe("0.643");
    expect(score(undefined)).toBe("–");
    expect(longDate("2026-12-12")).toBe("12 December 2026");
  });

  it("pluralises and names places", () => {
    expect(plural(1, "page")).toBe("1 page");
    expect(plural(3, "passage")).toBe("3 passages");
    expect(sectionOf(["Leave Types", "GitLab Parental Leave", "Eligibility"])).toBe("GitLab Parental Leave › Eligibility");
    expect(sectionOf(["Leave Types"])).toBe("Leave Types");
    expect(sectionOf([])).toBe("");
  });

  it("names the corpus sections in prose", () => {
    expect(sectionNames([])).toBe("the handbook");
    expect(sectionNames(["finance"])).toBe("the Finance section");
    expect(sectionNames(["people-group", "hiring", "new-thing"])).toBe("the People Group, Hiring and New thing sections");
    expect(shortRef("b14f73c44aabb89ca74fc038da39e45374da2914")).toBe("b14f73c");
    expect(shortRef(null)).toBe("unknown");
  });
});
