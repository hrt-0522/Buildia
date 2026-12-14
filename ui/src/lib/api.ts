import { useEffect, useState } from "react";
import { api, type ProductPath } from "./base";
import type { Problem } from "./schema";

// API（/api/v1）の型は schema.ts（tools/build_openapi.py が OpenAPI から作る）。ここでは読み書きの道具だけ
export type * from "./schema";

// 失敗は Problem Details（docs/api.md）。入口は code で分け、人には detail を見せる
export class ApiFailure extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly detail: string,
  ) {
    super(detail);
    this.name = "ApiFailure";
  }
  override toString(): string {
    return this.detail;
  }
}

async function failure(res: Response): Promise<ApiFailure> {
  if (res.status === 401)
    return new ApiFailure(401, "unauthorized", "ログインが要ります。受け口で画面の鍵を作り、ログインの URL（/login#…）を開いてください");
  try {
    const body = (await res.json()) as Partial<Problem>;
    if (typeof body.detail === "string") return new ApiFailure(res.status, body.code ?? "internal", body.detail);
  } catch {
    // 形が違う答えは、そのまま見せる
  }
  return new ApiFailure(res.status, "internal", `${res.status} ${res.statusText}`);
}

async function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  // 鍵は HttpOnly のクッキー（ログインで替えたもの）。ブラウザが Origin を付けるので、サーバーは送り元を確かめられる
  const res = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw await failure(res);
  return (await res.json()) as T;
}

export async function getJson<T>(url: string): Promise<T> {
  return send<T>("GET", url);
}

// アプリの外の API を 1 つ読む（アプリの一覧・鍵など）
export function useRootApi<T>(url: string): Loaded<T> {
  return useLoad(url, () => getJson<T>(url));
}

export function useRootList<T>(url: string): Loaded<T[]> {
  return useLoad(`list:${url}`, () => getAll<T>(url));
}

export async function postJson<T>(url: string, body: unknown): Promise<T> {
  return send<T>("POST", url, body);
}

export async function patchJson<T>(url: string, body: unknown): Promise<T> {
  return send<T>("PATCH", url, body);
}

export async function deleteJson<T>(url: string): Promise<T> {
  return send<T>("DELETE", url);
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
let sourceProduct: string | null = null;

function bump() {
  version += 1;
  for (const l of listeners) l(version);
}

// どの画面からでも、開いている画面の API を読み直す（失敗の「やり直す」、操作のあと）
export function refreshAll() {
  bump();
}

// 知らせの流れのつながり（左のペインの下に出す）
export type LinkState = "connected" | "connecting" | "offline" | "none";
let link: LinkState = "none";
const linkListeners = new Set<(l: LinkState) => void>();
function setLink(l: LinkState) {
  link = l;
  for (const f of linkListeners) f(l);
}

export function useLink(): LinkState {
  const [l, setL] = useState(link);
  useEffect(() => {
    linkListeners.add(setL);
    return () => {
      linkListeners.delete(setL);
    };
  }, []);
  return l;
}

function connect() {
  if (typeof EventSource === "undefined") return;
  const m = /^\/p\/([a-z0-9-]+)/.exec(window.location.pathname);
  const product = m?.[1] ?? null;
  if (source && sourceProduct === product) return;
  source?.close();
  source = null;
  sourceProduct = product;
  if (product === null) {
    setLink("none");
    return;
  }
  setLink("connecting");
  source = new EventSource(api("/events"));
  source.addEventListener("open", () => setLink("connected"));
  source.addEventListener("error", () => setLink("offline"));
  source.addEventListener("changed", bump);
}

export function useVersion(): number {
  const [v, setV] = useState(version);
  useEffect(() => {
    connect();
    const onMove = () => connect();
    window.addEventListener("popstate", onMove);
    listeners.add(setV);
    return () => {
      listeners.delete(setV);
      window.removeEventListener("popstate", onMove);
    };
  }, []);
  return v;
}

export type Loaded<T> = { data: T | null; error: ApiFailure | Error | null };

// 同じ道を同じ版で読むのは 1 回だけにする（上の帯と概要が同じ /overview を読むなど）。答えは読んだ全員が同じものを見る
const inflight = new Map<string, Promise<unknown>>();
function shared<T>(key: string, v: number, load: () => Promise<T>): Promise<T> {
  const id = `${v}:${key}`;
  let p = inflight.get(id) as Promise<T> | undefined;
  if (!p) {
    p = load();
    inflight.set(id, p);
    const drop = () => {
      if (inflight.get(id) === p) inflight.delete(id);
    };
    p.then(drop, drop);
  }
  return p;
}

function useLoad<T>(key: string, load: () => Promise<T>, enabled = true): Loaded<T> {
  const v = useVersion();
  const [state, setState] = useState<Loaded<T> & { key: string }>({ data: null, error: null, key });
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    shared(key, v, load)
      .then((data) => alive && setState({ data, error: null, key }))
      .catch(
        (e: unknown) =>
          alive && setState((s) => ({ data: s.key === key ? s.data : null, error: e instanceof Error ? e : new Error(String(e)), key })),
      );
    return () => {
      alive = false;
    };
  }, [key, v, enabled]);
  // 別の道に移ったら、前の道の中身は見せない
  return state.key === key ? { data: state.data, error: state.error } : { data: null, error: null };
}

// アプリの中の API を 1 つ読む（path は "/overview" など）
export function useApi<T>(path: ProductPath): Loaded<T> {
  const url = api(path);
  return useLoad(url, () => getJson<T>(url));
}

// アプリの中の一覧を全部読む（path は "/runs" など）
export function useList<T>(path: ProductPath, enabled = true): Loaded<T[]> {
  const url = api(path);
  return useLoad(`list:${url}`, () => getAll<T>(url), enabled);
}
