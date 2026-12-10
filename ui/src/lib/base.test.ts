import { describe, expect, it } from "vitest";
import { apiPath, productOf } from "./base";

describe("productOf", () => {
  it("アプリの画面なら、名前と中の道を返す", () => {
    expect(productOf("/p/demo/tasks")).toEqual({ name: "demo", base: "/p/demo", inner: "/tasks" });
    expect(productOf("/p/my-app")).toEqual({ name: "my-app", base: "/p/my-app", inner: "/" });
    expect(productOf("/p/my-app/")).toEqual({ name: "my-app", base: "/p/my-app", inner: "/" });
  });
  it("アプリの外なら、そのまま", () => {
    expect(productOf("/")).toEqual({ name: null, base: "", inner: "/" });
    expect(productOf("/tasks")).toEqual({ name: null, base: "", inner: "/tasks" });
  });
});

describe("apiPath", () => {
  it("アプリの画面の中なら、そのアプリの API", () => {
    expect(apiPath("/p/demo/tasks", "/tasks")).toBe("/api/v1/products/demo/tasks");
  });
  it("アプリの外なら、/api/v1 の下", () => {
    expect(apiPath("/", "/products")).toBe("/api/v1/products");
  });
});
