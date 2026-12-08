import { describe, expect, it } from "vitest";
import { yuan } from "./api";

describe("yuan", () => {
  it("formats integer cents as two decimals", () => {
    expect(yuan(86490)).toBe("864.90");
    expect(yuan(0)).toBe("0.00");
  });

  it("renders a dash for missing amounts", () => {
    expect(yuan(null)).toBe("—");
    expect(yuan(undefined)).toBe("—");
  });
});
