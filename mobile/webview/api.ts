import { opening } from "./session.ts";
import type { Mode, Move, Problem, Result } from "./session.ts";

export type Ticket = { problem: Problem; mode: Mode; token: string };
export type Transport = (
  url: string,
  init: {
    method: string;
    headers: Record<string, string>;
    body?: string;
    signal: AbortSignal;
    redirect: "error";
    credentials: "omit";
  },
) => Promise<Pick<Response, "status" | "headers" | "text">>;

export class Failure extends Error {
  constructor(code: Failure["code"]) {
    super(code);
    this.code = code;
  }
  readonly code: "network" | "generation" | "invalid" | "expired" | "unsupported" | "conflict" | "busy";
}

// URL の実装ごとに解釈が変わる省略形・ユーザー情報・パスは受け取らない。
export function endpoint(value: string | undefined, dev: boolean) {
  const parts = value?.match(/^(https?):\/\/([a-z0-9.-]+|\[::1\])(?::([1-9]\d{0,4}))?$/i);
  if (!parts || Number(parts[3]) > 65535) return;
  const [, scheme, host] = parts.map((part) => part?.toLowerCase());
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(host);
  if (local) {
    if (!dev) return;
  } else if (
    scheme !== "https" ||
    host.length > 253 ||
    !/\.[a-z]{2,63}$/.test(host) ||
    host.endsWith(".localhost") ||
    !host.split(".").every((label) => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))
  )
    return;
  return value + "/api/v1/portal/puzzles";
}

function invalid(): never {
  throw new Failure("invalid");
}

// #277 が返す空白なしの JSON に限定。重複キー（エスケープも含む）や
// 1.0、1e0 のように復号で区別を失う表記は再直列化で弾く。
function decode(raw: string) {
  if (raw.length > 8192) invalid();
  try {
    const data = JSON.parse(raw);
    if (data && typeof data === "object" && !Array.isArray(data) && JSON.stringify(data) === raw)
      return data as Record<string, unknown>;
  } catch {
    /* 応答の内容を例外に残さない */
  }
  return invalid();
}

export class Http {
  private base: string;
  private transport: Transport;
  constructor(base: string, transport: Transport) {
    this.base = base;
    this.transport = transport;
  }

  async request(
    path: string,
    signal: AbortSignal,
    body?: object,
    token?: string,
    method = body ? "POST" : "DELETE",
  ) {
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = "Bearer " + token;
    if (body) headers["Content-Type"] = "application/json";
    try {
      const response = await this.transport(this.base + path, {
        method,
        headers,
        signal,
        credentials: "omit",
        redirect: "error",
        body: JSON.stringify(body),
      });
      if (method === "DELETE" && response.status === 204) return {} as Record<string, unknown>;
      if (response.status === 401) throw new Failure("expired");
      if (response.status === 409) throw new Failure("conflict");
      if (response.status === 422 && (!token || method === "PUT")) throw new Failure("unsupported");
      if (
        method === "DELETE" ||
        !/^application\/json(?:;|$)/i.test(response.headers.get("content-type") ?? "")
      )
        invalid();
      const data = decode(await response.text());
      if (response.status === 503 && (!token || method === "PUT"))
        throw new Failure(data.detail === "混雑しています。時間を置いてください。" ? "busy" : "generation");
      if (response.status !== 200) invalid();
      return data;
    } catch (error) {
      throw error instanceof Failure ? error : new Failure("network");
    }
  }
}

export class Api extends Http {
  async issue(prompt: string, signal: AbortSignal): Promise<Ticket> {
    const data = await this.request("", signal, { prompt });
    const { problem, mode, token } = data;
    const checked = opening(problem, mode);
    if (
      Object.keys(data).length !== 3 ||
      !checked ||
      !/^[\w-]{24}$/.test(checked.attempt) ||
      typeof token !== "string" ||
      !/^[\w-]{42}[AEIMQUYcgkosw048]$/.test(token)
    )
      invalid();
    return { problem: problem as Problem, mode: mode as Mode, token };
  }

  async answer(ticket: Ticket, move: Move, signal: AbortSignal): Promise<Result> {
    const { attempt, operation, choice } = move;
    if (
      attempt !== ticket.problem.attempt ||
      !/^[a-f0-9]{32}$/.test(operation) ||
      (choice !== "left" && choice !== "right")
    )
      invalid();
    const data = await this.request("/" + attempt + "/answer", signal, { operation, choice }, ticket.token);
    if (
      Object.keys(data).length !== 4 ||
      data.attempt !== attempt ||
      data.operation !== operation ||
      data.choice !== choice ||
      typeof data.correct !== "boolean"
    )
      invalid();
    return { attempt, operation, choice, correct: data.correct };
  }

  async close(ticket: Ticket) {
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), 5000);
    try {
      await this.request("/" + ticket.problem.attempt, abort.signal, undefined, ticket.token);
    } catch {
      /* 端末では直ちに破棄。届かなければサーバーの期限で失効。 */
    } finally {
      clearTimeout(timer);
    }
  }
}
