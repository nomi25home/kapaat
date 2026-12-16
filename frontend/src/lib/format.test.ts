import { describe, expect, it } from "vitest";
import { daysUntil, formatMoney, isOverdue, isoDaysFromNow, parseMoney, warrantyStatus } from "./format";

describe("formatMoney", () => {
  it("formats with the instance currency", () => {
    expect(formatMoney(1234.5, "USD", "en-US")).toBe("$1,234.50");
    expect(formatMoney(10, "EUR", "en-US")).toBe("€10.00");
  });
  it("is empty for missing values and survives bad codes", () => {
    expect(formatMoney(null, "USD")).toBe("");
    expect(formatMoney(5, "NOPE")).toBe("5.00 NOPE");
  });
});

describe("parseMoney", () => {
  it("normalises valid input", () => {
    expect(parseMoney("12")).toBe("12.00");
    expect(parseMoney("1,234.5")).toBe("1234.50");
    expect(parseMoney(" 0.99 ")).toBe("0.99");
  });
  it("rejects invalid or empty input", () => {
    expect(parseMoney("")).toBeNull();
    expect(parseMoney("-3")).toBeNull();
    expect(parseMoney("1.234")).toBeNull();
    expect(parseMoney("abc")).toBeNull();
  });
});

describe("warrantyStatus", () => {
  const today = new Date(2026, 0, 10);
  it("counts calendar days", () => {
    expect(daysUntil("2026-01-11", today)).toBe(1);
    expect(daysUntil("2026-01-09", today)).toBe(-1);
  });
  it("labels expired, today, soon and ok", () => {
    expect(warrantyStatus("2026-01-09", today)?.tone).toBe("expired");
    expect(warrantyStatus("2026-01-10", today)?.label).toBe("Warranty ends today");
    expect(warrantyStatus("2026-01-11", today)?.label).toBe("Warranty ends in 1 day");
    expect(warrantyStatus("2026-02-09", today)?.tone).toBe("soon");
    expect(warrantyStatus("2026-03-01", today)?.tone).toBe("ok");
    expect(warrantyStatus(null, today)).toBeNull();
  });
});

describe("date helpers", () => {
  it("adds days across month ends", () => {
    expect(isoDaysFromNow(1, new Date(2026, 0, 31))).toBe("2026-02-01");
    expect(isoDaysFromNow(-7, new Date(2026, 0, 3))).toBe("2025-12-27");
  });
  it("knows when a due date has passed", () => {
    const now = new Date("2026-06-01T12:00:00Z");
    expect(isOverdue("2026-06-01T11:59:00Z", now)).toBe(true);
    expect(isOverdue("2026-06-01T12:01:00Z", now)).toBe(false);
    expect(isOverdue(null, now)).toBe(false);
  });
});
