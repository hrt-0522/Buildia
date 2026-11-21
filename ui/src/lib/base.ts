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

// API の道（"/api/…"・"/site/…"）に、今のアプリの頭を付ける
export function api(path: string): string {
  return currentBase() + path;
}
