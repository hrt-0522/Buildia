import { Failure, Http } from "./api.ts";
import { exact } from "./session.ts";

export const islandExample = "4人で5分、無音の謎解き。スマホは1台";
export const isGroup = (prompt: string) => /(?:[4４四]人|よにん)/.test(prompt.replace(/\s/g, ""));
const ids = [..."ABCDE"],
  kinds = ["animal", "plant"];
const animals = ["cat", "dog", "fox", "bear", "rabbit"],
  plants = ["rose", "pine", "palm", "cactus", "sunflower"];
type Island = { id: string; animal: string; plant: string };
type Clue = { kind: "animal" | "plant"; mark: string };
export type MapView = {
  version: 1;
  islands: Island[];
  turn: number;
  choices: string[];
  clues: Clue[];
  correct?: boolean;
};
export type Entropy = () => Uint8Array;
function invalid(): never {
  throw new Failure("invalid");
}
function hex(random: Entropy) {
  const bytes = random();
  if (!(bytes instanceof Uint8Array) || bytes.length !== 32) invalid();
  return Array.from(bytes, (n) => n.toString(16).padStart(2, "0")).join("");
}
function list(value: unknown, n: number): value is unknown[] {
  return Array.isArray(value) && value.length === n && Reflect.ownKeys(value).length === n + 1;
}
function same(a: unknown, b: unknown) {
  return JSON.stringify(a) === JSON.stringify(b);
}
// 復号済みの応答を検査し、公開項目だけを組み直す。
export function checkView(value: unknown): MapView {
  const done = exact(value, "version", "islands", "turn", "choices", "clues", "correct");
  if (!done && !exact(value, "version", "islands", "turn", "choices", "clues")) invalid();
  const { version, islands, turn, choices, clues } = value;
  if (
    version !== 1 ||
    !list(islands, 5) ||
    typeof turn !== "number" ||
    !Number.isInteger(turn) ||
    turn < 1 ||
    turn > 5 ||
    !list(clues, turn - 1)
  )
    invalid();
  const board = islands.map((entry, i) => {
    if (
      !exact(entry, "id", "animal", "plant") ||
      entry.id !== ids[i] ||
      typeof entry.animal !== "string" ||
      !animals.includes(entry.animal) ||
      typeof entry.plant !== "string" ||
      !plants.includes(entry.plant)
    )
      invalid();
    return { id: ids[i], animal: entry.animal, plant: entry.plant };
  });
  if (new Set(board.map((i) => i.animal)).size !== 5 || new Set(board.map((i) => i.plant)).size !== 5)
    invalid();
  const excluded = new Set<string>();
  const evidence = clues.map((entry): Clue => {
    if (!exact(entry, "kind", "mark")) invalid();
    const { kind, mark } = entry;
    if ((kind !== "animal" && kind !== "plant") || typeof mark !== "string") invalid();
    const found = board.find((i) => i[kind] === mark);
    if (!found || excluded.has(found.id)) invalid();
    excluded.add(found.id);
    return { kind, mark };
  });
  const allowed = done ? [] : turn === 5 ? ids : kinds;
  if (!list(choices, allowed.length) || !same(choices, allowed)) invalid();
  const view: MapView = { version, islands: board, turn, choices: [...allowed], clues: evidence };
  if (done) {
    if (turn !== 5 || typeof value.correct !== "boolean") invalid();
    view.correct = value.correct;
  }
  return view;
}
type Ticket = { attempt: string; token: string };
type Pending = { version: 1; revision: number; operation: string; turn: number; choice: string };

export class IslandRun {
  private http: Http;
  private random: Entropy;
  private clock: () => number;
  private budget?: { version: number; remainingMs: number; retry: string };
  private ticket?: Ticket;
  private revision = 0;
  private last?: MapView;
  private issuedPrompt?: string;
  private pending?: Pending;
  private uncertain?: string;
  private closed = false;
  deadline: number;
  constructor(http: Http, random: Entropy, clock: () => number, deadline: number) {
    this.http = http;
    this.random = random;
    this.clock = clock;
    this.deadline = deadline;
  }
  private limit(ms: unknown) {
    if (typeof ms !== "number" || !Number.isInteger(ms) || ms < 0 || ms > 300000) invalid();
    this.deadline = Math.min(this.deadline, this.clock() + ms);
    if (this.deadline <= this.clock()) throw new Failure("expired");
  }
  private async reserve(signal: AbortSignal) {
    this.budget ??= {
      version: 1,
      retry: hex(this.random),
      remainingMs: Math.floor(this.deadline - this.clock()),
    };
    if (this.budget.remainingMs <= 0) throw new Failure("expired");
    const data = await this.http.request("", signal, this.budget);
    const { attempt, token } = data;
    if (
      !exact(data, "attempt", "token", "remainingMs") ||
      typeof attempt !== "string" ||
      !/^[\w-]{24}$/.test(attempt) ||
      typeof token !== "string" ||
      !/^[\w-]{42}[AEIMQUYcgkosw048]$/.test(token)
    )
      invalid();
    if (this.closed) {
      void this.remove({ attempt, token });
      invalid();
    }
    if (signal.aborted) invalid();
    this.ticket = { attempt, token };
    this.limit(data.remainingMs);
  }
  private async snapshot(method: string, signal: AbortSignal, body?: object) {
    const { attempt, token } = this.ticket!;
    const suffix = method === "POST" ? "/moves" : "";
    const data = await this.http.request("/" + attempt + suffix, signal, body, token, method);
    if (
      signal.aborted ||
      this.closed ||
      !exact(data, "revision", "remainingMs", "view") ||
      typeof data.revision !== "number" ||
      !Number.isSafeInteger(data.revision) ||
      data.revision < 0
    )
      invalid();
    this.limit(data.remainingMs);
    const view = data.view === null ? null : checkView(data.view);
    if ((view === null) !== (data.revision === 0)) invalid();
    return { view, revision: data.revision };
  }
  async open(prompt: string, signal: AbortSignal) {
    if (!this.ticket) await this.reserve(signal);
    if (signal.aborted || this.closed) invalid();
    // 表示に失敗して再接続しただけなら再抽選しない。
    if (!this.uncertain && this.issuedPrompt === prompt && this.last) {
      const current = await this.snapshot("GET", signal);
      if (current.revision !== this.revision || !same(current.view, this.last)) invalid();
      return this.last;
    }
    // 直前の編集が届いたか分からないときは、現在の変更番号だけを取り直す。
    if (this.uncertain && this.uncertain !== prompt) {
      const state = await this.snapshot("GET", signal);
      if (
        (state.view && state.view.turn !== 1) ||
        state.revision < this.revision ||
        state.revision > this.revision + 1
      )
        invalid();
      this.revision = state.revision;
    }
    this.uncertain = prompt;
    const { revision, view } = await this.snapshot("PUT", signal, {
      version: 1,
      revision: this.revision,
      prompt,
    });
    if (!view || view.turn !== 1 || revision !== this.revision + 1) invalid();
    this.uncertain = undefined;
    this.issuedPrompt = prompt;
    this.revision = revision;
    this.last = view;
    return view;
  }
  async play(signal: AbortSignal, choice?: string) {
    const last = this.last!;
    if (choice !== undefined) {
      if (this.pending || !last.choices.includes(choice)) invalid();
      this.pending = {
        version: 1,
        revision: this.revision,
        operation: hex(this.random),
        turn: last.turn,
        choice,
      };
    }
    const move = this.pending;
    if (!move) invalid();
    const { revision, view } = await this.snapshot("POST", signal, move).catch(async (error) => {
      if (!signal.aborted && error instanceof Failure && error.code === "conflict") {
        // 競合した他の選択を自分の回答として表示しない。
        await this.snapshot("GET", signal);
      }
      throw error;
    });
    if (
      !view ||
      revision !== move.revision + 1 ||
      !same(last.islands, view.islands) ||
      !same(last.clues, view.clues.slice(0, last.clues.length))
    )
      invalid();
    if (move.turn < 5) {
      if (
        view.turn !== move.turn + 1 ||
        view.correct !== undefined ||
        view.clues.at(-1)?.kind !== move.choice
      )
        invalid();
    } else {
      const selected = last.islands.find((i) => i.id === move.choice)!;
      if (view.correct !== last.clues.every((c) => selected[c.kind] !== c.mark)) invalid();
    }
    // 遅着なら再送できるよう、親の期限と世代の確認まで操作を保留する。
    return () => {
      if (signal.aborted || this.pending !== move || this.closed) invalid();
      this.pending = undefined;
      this.revision = revision;
      this.last = view;
      return view;
    };
  }
  close() {
    this.closed = true;
    if (this.ticket) void this.remove(this.ticket);
    this.ticket = undefined;
    this.budget = undefined;
  }
  private async remove({ attempt, token }: Ticket) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    try {
      await this.http.request("/" + attempt, controller.signal, undefined, token);
    } catch {
      /* 資格は再利用せずサーバーの失効に任せる。 */
    } finally {
      clearTimeout(timer);
    }
  }
}
