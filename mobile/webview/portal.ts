import { IslandRun, isGroup, type Entropy, type MapView } from "./islands.ts";
import { Http, Api, endpoint, Failure } from "./api.ts";
import type { Ticket, Transport } from "./api.ts";
import type { Move, Result } from "./session.ts";

export const examples = [
  "月の箱を探したい。箱を横に並べて",
  "星の箱を探したい。1枚ずつめくって決めたい",
  "1人で海賊の宝探しパズルを1問",
  "あと５分、１人で無音のパズルを１問。１枚ずつめくって決定",
];
type Phase =
  "input" | "preparing" | "loading" | "playing" | "answering" | "resend" | "applying" | "done" | "failed";
type Reason = Failure["code"] | "timeout" | "budget" | "config" | "display";
export type Measurement = {
  stage: "open" | "answer";
  outcome: Reason | "cancelled" | "ready" | "applied";
  ms: number;
  attempt?: string;
  retry: boolean;
};
type Game = Pick<Ticket, "problem" | "mode"> & {
  onReady(id: string): void;
  onChoose(move: Move): Promise<void>;
  onClose(id: string): void;
  onFailure(reason: string): void;
  onApplied(): void;
};

export type IslandGame = {
  keyId: number;
  view: MapView;
  ready(): void;
  choose(choice: string): Promise<void>;
  applied(): void;
  close(): void;
  fail(): void;
};
export class Portal {
  island?: IslandGame;
  private run?: IslandRun;
  private groupApi?: Http;
  private entropy?: Entropy;
  private deadline = Infinity;
  cannotResume = false;
  get group() {
    return isGroup(this.prompt);
  }
  get canEdit() {
    return !this.island || (this.island.view.turn === 1 && ["loading", "playing"].includes(this.phase));
  }

  phase: Phase = "input";
  error?: Reason;
  prompt = "";
  game?: Game;
  remaining?: number;
  elapsed = 0;
  private api?: Api;
  private clock: () => number;
  private render: () => void;
  private apply: (r: Result) => boolean;
  private record: (m: Measurement) => void;
  private first?: number;
  private budget = false;
  private started = 0;
  private measurement?: { stage: Measurement["stage"]; start: number; deadline: number; retry: boolean };
  private pending?: Move;
  private ticket?: Ticket;
  private request?: AbortController;
  private generation = 0;

  constructor(
    origin: string | undefined,
    dev: boolean,
    transport: Transport,
    clock: () => number,
    render: () => void,
    apply: (r: Result) => boolean,
    record: (m: Measurement) => void,
    entropy?: Entropy,
  ) {
    const base = endpoint(origin, dev);
    if (base) {
      this.api = new Api(base, transport);
      this.groupApi = new Http(base.replace(/puzzles$/, "islands"), transport);
    } else this.error = "config";
    this.clock = clock;
    this.render = render;
    this.apply = apply;
    this.record = record;
    this.entropy = entropy;
  }

  private finish(outcome: Measurement["outcome"]) {
    const m = this.measurement;
    if (!m) return;
    this.measurement = undefined;
    this.record({
      outcome,
      stage: m.stage,
      retry: m.retry,
      attempt: this.ticket?.problem.attempt,
      ms: Math.round(this.clock() - m.start),
    });
  }

  private discard() {
    if (this.run) {
      this.deadline = Math.min(this.deadline, this.run.deadline);
      this.run.close();
      this.run = undefined;
    }
  }
  private release() {
    this.island = undefined;
    ++this.generation;
    this.request?.abort();
    this.request = undefined;
    if (this.ticket) void this.api?.close(this.ticket);
    this.game = this.ticket = this.pending = undefined;
  }

  private change(phase: Phase, error?: Reason) {
    this.phase = phase;
    this.error = error;
    this.render();
  }

  private fail(reason: Reason) {
    this.finish(reason);
    if (this.run && ((!this.canEdit && this.island) || ["expired", "invalid", "conflict"].includes(reason))) {
      this.cannotResume = true;
    }
    if (this.cannotResume || reason === "budget") this.discard();
    this.release();
    this.change("failed", reason);
  }

  edit() {
    if (!this.canEdit || this.cannotResume) return;
    this.finish("cancelled");
    this.release();
    this.change("input", this.api ? undefined : "config");
  }

  end() {
    this.cannotResume = false;
    this.discard();
    this.island = undefined;
    this.deadline = Infinity;
    this.first = this.remaining = undefined;
    this.budget = false;
    this.edit();
  }

  private expires(first: number) {
    return Math.min(first + 300000, this.deadline, this.run?.deadline ?? Infinity);
  }

  nextUpdate() {
    if (this.first === undefined || this.phase === "done" || this.error === "budget") return;
    const now = this.clock();
    const deadlines: number[] = [];
    if (this.budget) deadlines.push(this.expires(this.first) - now, 1000);
    if (this.measurement) deadlines.push(this.measurement.deadline - now, 1000);
    if (deadlines.length) return Math.max(1, Math.min(...deadlines));
  }

  private beginAnswer(retry: boolean) {
    const start = this.clock();
    this.measurement = { stage: "answer", start, deadline: start + 15000, retry };
  }

  // タイマーが遅れても、通知を反映する直前に同じ期限を検査する。
  tick() {
    if (this.first === undefined || this.phase === "done") return;
    const now = this.clock();
    const remaining = this.budget
      ? Math.max(0, Math.ceil((this.expires(this.first) - now) / 1000))
      : undefined;
    const elapsed = Math.floor((now - this.started) / 1000);
    const changed = this.remaining !== remaining || this.elapsed !== elapsed;
    this.remaining = remaining;
    this.elapsed = elapsed;
    if (remaining === 0) {
      if (this.error !== "budget") this.fail("budget");
    } else if (this.measurement && now >= this.measurement.deadline) {
      if (this.phase === "answering") {
        this.finish("timeout");
        this.request?.abort();
        this.request = undefined;
        this.change("resend", "timeout");
      } else this.fail("timeout");
    } else if (changed) this.render();
  }

  private active(id: number) {
    this.tick();
    return id === this.generation;
  }

  async send(prompt: string) {
    if (this.phase !== "input" || !prompt.trim() || !this.api) return;
    this.prompt = prompt;
    await this.open();
  }

  async retry() {
    this.tick();
    if (this.cannotResume) return;
    if (this.phase === "resend" && this.island) await this.groupMove();
    else if (this.phase === "resend") await this.answer(true);
    else if (this.phase === "failed" && this.error !== "budget") await this.open();
  }

  private async open() {
    const api = this.api!;
    const id = ++this.generation;
    this.started = this.clock();
    const retry = this.first !== undefined;
    this.first ??= this.started;
    this.budget ||= this.group || /[5５五]分/.test(this.prompt.replace(/\s/g, ""));
    this.tick();
    if (id !== this.generation || this.remaining === 0) return;
    this.measurement = { stage: "open", start: this.started, deadline: this.started + 60000, retry };
    const request = (this.request = new AbortController());
    this.change("preparing");
    try {
      if (this.group) {
        if (!this.entropy) throw new Failure("invalid");
        this.run ??= new IslandRun(
          this.groupApi!,
          this.entropy,
          this.clock,
          Math.min(this.first + 300000, this.deadline),
        );
        const view = await this.run.open(this.prompt, request.signal);
        if (this.active(id)) this.mountGroup(id, view);
        return;
      }
      this.discard();
      const ticket = await api.issue(this.prompt, request.signal);
      if (!this.active(id)) {
        void api.close(ticket);
        return;
      }
      this.ticket = ticket;
      this.mount(id, ticket.problem, ticket.mode);
    } catch (error) {
      if (this.active(id)) this.fail(error instanceof Failure ? error.code : "invalid");
    }
  }

  private mountGroup(id: number, view: MapView) {
    this.island = {
      keyId: id,
      view,
      ready: () => {
        if (!this.active(id) || this.phase !== "loading") return;
        this.finish("ready");
        this.change("playing");
      },
      choose: async (choice) => {
        if (!this.active(id) || this.phase !== "playing" || !this.island?.view.choices.includes(choice))
          return;
        await this.groupMove(choice);
      },
      applied: () => {
        if (!this.active(id) || this.phase !== "applying") return;
        this.finish("applied");
        this.change(this.island?.view.correct === undefined ? "playing" : "done");
      },
      close: () => {
        if (id === this.generation) this.end();
      },
      fail: () => {
        if (this.active(id)) this.fail("display");
      },
    };
    this.change("loading");
  }

  private async groupMove(choice?: string) {
    const id = this.generation;
    const request = (this.request = new AbortController());
    this.beginAnswer(choice === undefined);
    this.change("answering");
    try {
      const accept = await this.run!.play(request.signal, choice);
      if (!this.active(id) || request !== this.request) return;
      // 通信は期限内に完了。計測の起点と5分の総枠はそのまま、表示通知だけを待つ。
      this.island = { ...this.island!, view: accept() };
      this.measurement!.deadline = this.clock() + 10000;
      this.change("applying");
    } catch (error) {
      if (!this.active(id) || request !== this.request) return;
      if (error instanceof Failure && error.code === "network") {
        this.finish("network");
        this.change("resend", "network");
      } else this.fail(error instanceof Failure ? error.code : "invalid");
    }
  }

  private mount(id: number, problem: Ticket["problem"], mode: Ticket["mode"]) {
    this.game = {
      problem,
      mode,
      onReady: (attempt) => {
        if (!this.active(id) || this.phase !== "loading" || attempt !== problem.attempt) return;
        this.finish("ready");
        this.change("playing");
      },
      onChoose: async (move) => {
        if (!this.active(id) || this.phase !== "playing" || move.attempt !== problem.attempt) return;
        this.pending = { ...move };
        await this.answer(false);
      },
      onClose: (attempt) => {
        if (id === this.generation && attempt === problem.attempt) this.end();
      },
      onFailure: (reason) => {
        if (this.active(id)) this.fail(reason === "timeout" ? "timeout" : "display");
      },
      onApplied: () => {
        if (!this.active(id) || this.phase !== "applying") return;
        this.finish("applied");
        this.change("done");
      },
    };
    this.change("loading");
  }

  private async answer(retry: boolean) {
    const id = this.generation;
    const request = (this.request = new AbortController());
    this.beginAnswer(retry);
    this.change("answering");
    try {
      const result = await this.api!.answer(this.ticket!, this.pending!, request.signal);
      if (!this.active(id) || request !== this.request) return;
      this.change("applying");
      if (!this.apply(result) && id === this.generation) this.fail("display");
    } catch (error) {
      if (!this.active(id) || request !== this.request) return;
      if (error instanceof Failure && error.code === "network") {
        this.finish("network");
        this.change("resend", "network");
      } else this.fail(error instanceof Failure ? error.code : "invalid");
    }
  }
}
