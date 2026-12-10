import { describe, expect, it } from "vitest";

import { safeNextPath } from "./safe-next";

describe("safeNextPath", () => {
  it("keeps same-site paths", () => {
    expect(safeNextPath("/backlog")).toBe("/backlog");
    expect(safeNextPath("/projects/abc?tab=team")).toBe("/projects/abc?tab=team");
  });

  it("falls back to / for missing or outside destinations", () => {
    for (const bad of [null, undefined, "", "https://evil.example.com", "//evil.example.com", "/\\evil.example.com", "javascript:alert(1)", "backlog"]) {
      expect(safeNextPath(bad)).toBe("/");
    }
  });
});
