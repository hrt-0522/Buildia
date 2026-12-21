type Side = "left" | "right";
type Icon = "moon" | "star";
export type Mode = "pair" | "flip";
export type Problem = {
  version: 1;
  component: "chestChoice";
  attempt: string;
  clue: `海賊の宝は${"星" | "月"}の印の箱にある。どちらかな？`;
  choices: readonly [{ id: "left"; icon: Icon }, { id: "right"; icon: Icon }];
};
export type Move = { attempt: string; operation: string; choice: Side };
export type Result = Move & { correct: boolean };
type Notice =
  | { type: "boot" | "failure" }
  | { type: "ready" | "close"; attempt: string }
  | ({ type: "choose" | "applied" } & Move);

export function exact<K extends string>(value: unknown, ...keys: K[]): value is Record<K, unknown> {
  return (
    !!value &&
    typeof value === "object" &&
    Object.getPrototypeOf(value) === Object.prototype &&
    Reflect.ownKeys(value).length === keys.length &&
    keys.every((key) => {
      const field = Object.getOwnPropertyDescriptor(value, key);
      return field?.enumerable && "value" in field;
    })
  );
}

function card(value: unknown, id: Side): value is { id: Side; icon: Icon } {
  return exact(value, "id", "icon") && value.id === id && (value.icon === "moon" || value.icon === "star");
}

// 復号済みのデータを検査し、許可した値だけで新しいメッセージを作る。
export function opening(problem: unknown, mode: unknown) {
  if (
    (mode !== "pair" && mode !== "flip") ||
    !exact(problem, "version", "component", "attempt", "clue", "choices")
  )
    return null;
  const { version, component, attempt, clue, choices } = problem;
  if (
    version !== 1 ||
    component !== "chestChoice" ||
    typeof attempt !== "string" ||
    !/^[A-Za-z0-9_-]{1,64}$/.test(attempt) ||
    (clue !== "海賊の宝は星の印の箱にある。どちらかな？" &&
      clue !== "海賊の宝は月の印の箱にある。どちらかな？") ||
    !Array.isArray(choices) ||
    choices.length !== 2 ||
    Object.getPrototypeOf(choices) !== Array.prototype ||
    Reflect.ownKeys(choices).length !== 3 ||
    !card(Object.getOwnPropertyDescriptor(choices, "0")?.value, "left") ||
    !card(Object.getOwnPropertyDescriptor(choices, "1")?.value, "right") ||
    choices[0].icon === choices[1].icon
  )
    return null;
  const cards = [
    { id: "left", icon: choices[0].icon },
    { id: "right", icon: choices[1].icon },
  ];
  return {
    attempt,
    start: JSON.stringify({ problem: { version, component, attempt, clue, choices: cards }, mode }),
  };
}

export function allowNavigation(url: string) {
  return url === "about:blank";
}

export class Session {
  readonly start: string;
  readonly attempt: string;
  private phase: "loading" | "opening" | "playing" | "waiting" | "applying" | "done" | "closed" = "loading";
  private pending?: Move;

  constructor(input: NonNullable<ReturnType<typeof opening>>) {
    this.start = input.start;
    this.attempt = input.attempt;
  }

  stop() {
    if (this.phase === "closed") return false;
    this.phase = "closed";
    return true;
  }

  private matches(data: Record<keyof Move, unknown>) {
    return (
      this.pending &&
      data.attempt === this.attempt &&
      data.operation === this.pending.operation &&
      data.choice === this.pending.choice
    );
  }

  result(data: unknown) {
    if (
      this.phase !== "waiting" ||
      !exact(data, "attempt", "operation", "choice", "correct") ||
      typeof data.correct !== "boolean" ||
      !this.matches(data)
    )
      return null;
    this.phase = "applying";
    return JSON.stringify({ ...this.pending, correct: data.correct });
  }

  receive(url: string, raw: unknown, android = false): Notice | null {
    // AndroidX WebMessageListener は不透明なオリジンを文字列 null で返す。
    if (
      (!allowNavigation(url) && !(android && url === "null")) ||
      this.phase === "closed" ||
      typeof raw !== "string" ||
      raw.length > 512
    )
      return null;
    let event: unknown;
    try {
      event = JSON.parse(raw);
    } catch {
      return null;
    }
    if (JSON.stringify(event) !== raw) return null;
    if (exact(event, "type")) {
      if (event.type === "failure") return { type: "failure" };
      if (event.type === "boot" && this.phase === "loading") {
        this.phase = "opening";
        return { type: "boot" };
      }
    }
    const attempt = this.attempt;
    if (exact(event, "type", "attempt") && event.attempt === attempt) {
      if (event.type === "ready" && this.phase === "opening") {
        this.phase = "playing";
        return { type: "ready", attempt };
      }
      if (event.type === "close" && this.phase !== "loading" && this.phase !== "opening") {
        this.stop();
        return { type: "close", attempt };
      }
    }
    if (!exact(event, "type", "attempt", "operation", "choice") || event.attempt !== attempt) return null;
    const { type, operation, choice } = event;
    if (
      typeof operation !== "string" ||
      !/^[a-f0-9]{32}$/.test(operation) ||
      (choice !== "left" && choice !== "right")
    )
      return null;
    if (type === "choose" && this.phase === "playing") {
      this.pending = { attempt, operation, choice };
      this.phase = "waiting";
      return { type, ...this.pending };
    }
    if (type === "applied" && this.phase === "applying" && this.matches(event)) {
      this.phase = "done";
      return { type, attempt, operation, choice };
    }
    return null;
  }
}
