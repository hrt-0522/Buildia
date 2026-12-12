import { describe, expect, it } from "vitest";
import { isCurrent, pageLabel } from "./nav";

describe("画面の名前", () => {
  it("子の道は親の名前", () => {
    expect(pageLabel("/")).toBe("いま動いているもの");
    expect(pageLabel("/runs/T1-impl")).toBe("実行の一覧");
    expect(pageLabel("/settings")).toBe("アプリの設定");
  });
  it("今いる場所", () => {
    expect(isCurrent("/", "/")).toBe(true);
    expect(isCurrent("/", "/tasks")).toBe(false);
    expect(isCurrent("/runs", "/runs/x")).toBe(true);
    expect(isCurrent("/run", "/runs")).toBe(false);
  });
});
