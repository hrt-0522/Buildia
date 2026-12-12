import type { ReactNode } from "react";
import { Badge as ToneBadge, type Tone } from "../components/Badge";
import { ErrorState, Skeleton } from "../components/States";

// 画面の部品の入口。画面は components/ の部品をここから使う（docs/screens.md#principles）

export function Title({ children, note, actions }: { children: ReactNode; note?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end gap-x-6 gap-y-3">
      <div className="min-w-0 flex-1">
        <h1 className="text-xl font-semibold tracking-tight">{children}</h1>
        {note && <p className="mt-1 max-w-3xl text-[13px] leading-relaxed text-muted">{note}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Section({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="mb-8">
      <div className="mb-3 flex items-center gap-3">
        <h2 className="text-sm font-semibold">{title}</h2>
        {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <ToneBadge tone={tone}>{children}</ToneBadge>;
}

// 読み込み中は骨組み、読めなければ理由とやり直すボタン
export function Loading({ error, rows }: { error: unknown; rows?: number }) {
  return error ? <ErrorState error={error} /> : <Skeleton rows={rows} />;
}

export function verdictTone(verdict: string | null): Tone {
  if (verdict === "passed") return "good";
  if (verdict === "rate_limited") return "wait";
  if (verdict === null) return "busy";
  return "bad";
}

// 押せる文字のリンクの見た目
export const LINK = "text-accent underline-offset-2 hover:underline";
