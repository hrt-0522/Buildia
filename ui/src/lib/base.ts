import type { ProductRoute, RootRoute } from "./schema";

// アプリ（プロダクト）ごとの画面は /p/<名前>/… の下にある（M8）。API と画面の道は、ここで頭を付ける。

const PRODUCT = /^\/p\/([a-z0-9-]+)(\/.*)?$/;

export function productOf(pathname: string): { name: string | null; base: string; inner: string } {
  const m = PRODUCT.exec(pathname);
  if (!m) return { name: null, base: "", inner: pathname };
  const name = m[1] ?? "";
  return { name, base: `/p/${name}`, inner: m[2] ?? "/" };
}

export function currentBase(): string {
  return typeof window === "undefined" ? "" : productOf(window.location.pathname).base;
}

// 画面の中の道（"/tasks" など）に、今のアプリの頭を付ける。"/p/…" と外への道はそのまま
export function withBase(href: string): string {
  if (!href.startsWith("/") || href.startsWith("/p/")) return href;
  return currentBase() + href;
}

// API（/api/v1）の道。アプリの画面の中なら、そのアプリの API（/api/v1/products/<名前>/…）にする
// 画面が呼べる道は、OpenAPI にある道だけ（schema.ts の型。無い道は型の検査で落ちる。#174）
export type ProductPath = ProductRoute | `${ProductRoute}?${string}`;
export type RootPath = RootRoute | `${RootRoute}?${string}`;

export function apiPath(pathname: string, path: ProductPath | RootPath): string {
  const { name } = productOf(pathname);
  return name === null ? `/api/v1${path}` : `/api/v1/products/${name}${path}`;
}

export function api(path: ProductPath): string {
  return apiPath(typeof window === "undefined" ? "/" : window.location.pathname, path);
}

// アプリの外の API（アプリの一覧・fleet など）
export function rootApi(path: RootPath): string {
  return `/api/v1${path}`;
}
