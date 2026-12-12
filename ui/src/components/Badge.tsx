import type { ReactNode } from "react";

// 状態のバッジ。色だけで伝えないよう、印（点）と文字を必ず出す
export type Tone = "good" | "bad" | "wait" | "busy" | "plain";

const TONE: Record<Tone, string> = {
  good: "bg-good-soft text-good",
  bad: "bg-bad-soft text-bad",
  wait: "bg-wait-soft text-wait",
  busy: "bg-busy-soft text-busy",
  plain: "bg-surface-2 text-muted",
};

const DOT: Record<Tone, string> = {
  good: "bg-good",
  bad: "bg-bad",
  wait: "bg-wait",
  busy: "bg-busy",
  plain: "bg-subtle",
};

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex max-w-full items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${TONE[tone]}`}
    >
      <span aria-hidden="true" className={`size-1.5 shrink-0 rounded-full ${DOT[tone]}`} />
      <span className="truncate">{children}</span>
    </span>
  );
}

// 数のしるし。読み上げは「（N 件）」（横の名前と重ねない）
export function CountBadge({ count, tone = "plain" }: { count: number; tone?: Tone }) {
  if (count <= 0) return null;
  return (
    <span
      className={`ml-auto inline-flex min-w-5 items-center justify-center rounded-full px-1.5 text-[11px] font-semibold tabular-nums ${TONE[tone]}`}
    >
      <span aria-hidden="true">{count}</span>
      <span className="sr-only">（{count} 件）</span>
    </span>
  );
}
