import { describe, expect, it } from "vitest";
import { layout } from "./graph";

describe("layout", () => {
  it("依存先より右の列に置く", () => {
    const placed = layout([
      { id: "T1", deps: [] },
      { id: "T2", deps: [] },
      { id: "T3", deps: ["T1", "T2"] },
      { id: "T9", deps: ["T3", "T1"] },
    ]);
    expect(placed).toEqual([
      { id: "T1", col: 0, row: 0 },
      { id: "T2", col: 0, row: 1 },
      { id: "T3", col: 1, row: 0 },
      { id: "T9", col: 2, row: 0 },
    ]);
  });

  it("一覧に無い依存先と循環では止まらない", () => {
    const placed = layout([
      { id: "A", deps: ["X"] },
      { id: "B", deps: ["C"] },
      { id: "C", deps: ["B"] },
    ]);
    expect(placed.map((p) => p.id)).toEqual(["A", "B", "C"]);
    expect(placed[0]?.col).toBe(0);
  });
});
