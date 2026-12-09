import { describe, expect, it } from "vitest";

import { groupSkips } from "./import-skips";
import type { LeadImportSkip } from "./types";

const skip = (row_number: number, reason: string): LeadImportSkip => ({
  row_number,
  reason,
  raw_row: {},
});

describe("groupSkips", () => {
  it("returns nothing for no skips", () => {
    expect(groupSkips([])).toEqual([]);
  });

  it("groups by reason, most common first", () => {
    const groups = groupSkips([
      skip(2, "email is empty"),
      skip(3, "invalid email format"),
      skip(4, "email is empty"),
    ]);
    expect(groups.map((g) => [g.reason, g.count])).toEqual([
      ["email is empty", 2],
      ["invalid email format", 1],
    ]);
  });

  it("keeps the row numbers so the user can find them in the file", () => {
    const [group] = groupSkips([skip(7, "email is empty"), skip(9, "email is empty")]);
    expect(group.rows).toEqual([7, 9]);
  });

  it("caps the listed rows but still counts every skip", () => {
    const many = Array.from({ length: 50 }, (_, i) => skip(i + 2, "email is empty"));
    const [group] = groupSkips(many, 3);
    expect(group.count).toBe(50);
    expect(group.rows).toEqual([2, 3, 4]);
  });
});
