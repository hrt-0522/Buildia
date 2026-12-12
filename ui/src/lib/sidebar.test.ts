import { describe, expect, it } from "vitest";
import { clampWidth, readSidebar, SIDEBAR } from "./sidebar";

describe("左のペインの幅", () => {
  it("決めた幅の中に収める", () => {
    expect(clampWidth(10)).toBe(SIDEBAR.min);
    expect(clampWidth(9999)).toBe(SIDEBAR.max);
    expect(clampWidth(300.4)).toBe(300);
  });
  it("覚えた値が壊れていれば、既定に戻す", () => {
    expect(readSidebar(null)).toEqual({ width: SIDEBAR.initial, collapsed: false });
    expect(readSidebar("{")).toEqual({ width: SIDEBAR.initial, collapsed: false });
    expect(readSidebar('{"width": 1000, "collapsed": true}')).toEqual({ width: SIDEBAR.max, collapsed: true });
  });
});
