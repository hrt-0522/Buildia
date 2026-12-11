import { useEffect, useState } from "react";
import { api } from "./base";
import type { Problem } from "./schema";

// API（/api/v1）の型は schema.ts（tools/build_openapi.py が OpenAPI から作る）。ここでは読み書きの道具だけ
export type * from "./schema";

// 失敗は Problem Details（docs/api.md）。人には detail を見せる
async function failure(res: Response): Promise<Error> {
  if (res.status === 401) return new Error("ログインが要ります。受け口で画面の鍵を作り、ログインの URL（/login#…）を開いてください");
  try {
    const body = (await res.json()) as Partial<Problem>;
    if (typeof body.detail === "string") return new Error(`${res.status} ${body.detail}`);
  } catch {
    // 形が違う答えは、そのまま見せる
  }
  return new Error(`${res.status} ${res.statusText}`);
}

export async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw await failure(res);
  return (await res.json()) as T;
}

export async function postJson<T>(url: string, body: unknown): Promise<T> {
  // 鍵は HttpOnly のクッキー（ログインで替えたもの）。ブラウザが Origin を付けるので、サーバーは送り元を確かめられる
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw await failure(res);
  return (await res.json()) as T;
}

// 一覧（{items, next_cursor}）を最後のページまで読む。画面は一覧を全部見せる
const MAX_PAGES = 50;

export async function getAll<T>(url: string): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  for (let i = 0; i < MAX_PAGES; i += 1) {
    const sep = url.includes("?") ? "&" : "?";
    const page: { items: T[]; next_cursor: string | null } = await getJson(
      `${url}${sep}limit=200${cursor === null ? "" : `&cursor=${encodeURIComponent(cursor)}`}`,
    );
    items.push(...page.items);
    cursor = page.next_cursor;
    if (cursor === null) break;
  }
  return items;
}

// 状態か記録が変わったら増える数。画面はこれを見て読み直す（…/events）
let version = 0;
const listeners = new Set<(v: number) => void>();
let source: EventSource | null = null;

function connect() {
  if (source || typeof EventSource === "undefined" || !window.location.pathname.startsWith("/p/")) return;
  source = new EventSource(api("/events"));
  source.addEventListener("changed", () => {
    version += 1;
    for (const l of listeners) l(version);
  });
}

export function useVersion(): number {
  const [v, setV] = useState(version);
  useEffect(() => {
    connect();
    listeners.add(setV);
    return () => {
      listeners.delete(setV);
    };
  }, []);
  return v;
}

function useLoad<T>(key: string, load: () => Promise<T>): { data: T | null; error: string | null } {
  const v = useVersion();
  const [state, setState] = useState<{ data: T | null; error: string | null }>({ data: null, error: null });
  useEffect(() => {
    let alive = true;
    load()
      .then((data) => alive && setState({ data, error: null }))
      .catch((e: unknown) => alive && setState((s) => ({ data: s.data, error: String(e) })));
    return () => {
      alive = false;
    };
  }, [key, v]);
  return state;
}

// アプリの中の API を 1 つ読む（path は "/overview" など）
export function useApi<T>(path: string): { data: T | null; error: string | null } {
  const url = api(path);
  return useLoad(url, () => getJson<T>(url));
}

// アプリの中の一覧を全部読む（path は "/runs" など）
export function useList<T>(path: string): { data: T[] | null; error: string | null } {
  const url = api(path);
  return useLoad(`list:${url}`, () => getAll<T>(url));
}
