import type { ReactNode } from "react";
import { ApiFailure, refreshAll } from "../lib/api";
import { Button } from "./Button";
import { Icon, type IconName } from "./Icon";

// 読み込み中：形だけの骨組み（最初の読み込みだけ。読み直しの間は前の中身を見せたまま）
export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" aria-live="polite" className="space-y-3" data-testid="skeleton">
      <span className="sr-only">読んでいます</span>
      <div className="ac-skeleton h-6 w-48 rounded-md" />
      <div className="ac-skeleton h-4 w-80 max-w-full rounded-md" />
      <div className="mt-6 space-y-2 rounded-lg border border-border bg-surface p-4">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className="ac-skeleton h-8 rounded-md" style={{ width: `${92 - i * 7}%` }} />
        ))}
      </div>
    </div>
  );
}

function describe(error: unknown): { status: number | null; detail: string } {
  if (error instanceof ApiFailure) return { status: error.status, detail: error.detail };
  return { status: null, detail: String(error).replace(/^Error: /, "") };
}

// 読めなかった：理由（Problem Details の detail）と、やり直すボタン。401 ならログインの案内
export function ErrorState({ error, retry = refreshAll }: { error: unknown; retry?: () => void }) {
  const { status, detail } = describe(error);
  const login = status === 401;
  return (
    <div role="alert" data-testid="error-state" className="rounded-lg border border-bad/40 bg-bad-soft p-4 text-fg">
      <div className="flex items-start gap-3">
        <Icon name="alert" size={18} className="mt-0.5 text-bad" />
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{login ? "ログインが要ります" : "読めませんでした"}</p>
          <p className="mt-1 break-words text-[13px] text-muted" data-testid="error-detail">
            {login
              ? "受け口で画面の鍵を作り、ログインの URL（/login#…）を開いてください。"
              : detail}
            {status !== null && !login && <span className="ml-2 font-mono text-xs">（{status}）</span>}
          </p>
          {!login && (
            <Button className="mt-3" size="sm" icon="refresh" onClick={retry}>
              やり直す
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

// 空のとき：何をすると埋まるかを 1 文で
export function EmptyState({ icon = "inbox", title, children }: { icon?: IconName; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center rounded-lg border border-dashed border-border-strong bg-surface px-6 py-10 text-center">
      <Icon name={icon} size={22} className="text-subtle" />
      <p className="mt-2 font-medium">{title}</p>
      {children && <div className="mt-1 max-w-md text-[13px] text-muted">{children}</div>}
    </div>
  );
}
