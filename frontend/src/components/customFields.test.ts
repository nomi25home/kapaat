import { describe, expect, it } from "vitest";
import type { FieldDef } from "../api/types";
import { draftFromValues, draftToPayload, filledCustom, formatCustom } from "./customFields";

describe("custom field payloads", () => {
  it("leaves empty fields out on create", () => {
    expect(draftToPayload({ "1": " red ", "2": "", "3": false, "4": true })).toEqual({ "1": "red", "4": true });
  });
  it("clears fields that had a value on edit", () => {
    const previous = { "1": "red", "2": 5, "3": true };
    expect(draftToPayload({ "1": "", "2": "6", "3": false }, previous)).toEqual({ "1": null, "2": "6", "3": null });
  });
  it("round-trips stored values into form state", () => {
    expect(draftFromValues({ "1": 5, "2": true, "3": "x" })).toEqual({ "1": "5", "2": true, "3": "x" });
    expect(filledCustom({ "1": "x", "2": "", "3": false, "4": true })).toBe(2);
  });
});

describe("formatCustom", () => {
  const f = (type: FieldDef["type"]): FieldDef => ({ id: 1, name: "F", type, position: 0, archived: false });
  it("formats by type", () => {
    expect(formatCustom(f("yes_no"), true)).toBe("Yes");
    expect(formatCustom(f("yes_no"), false)).toBe("No");
    expect(formatCustom(f("number"), 18)).toBe("18");
    expect(formatCustom(f("date"), "2026-05-01")).toMatch(/2026/);
  });
});
