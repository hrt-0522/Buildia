import type { HTMLAttributes, ReactNode } from "react";

export function Card({
  title,
  actions,
  children,
  className = "",
  padded = true,
  ...rest
}: Omit<HTMLAttributes<HTMLElement>, "title"> & {
  title?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
  padded?: boolean;
}) {
  return (
    <section className={`rounded-lg border border-border bg-surface ${className}`} {...rest}>
      {(title || actions) && (
        <header className="flex min-h-11 items-center gap-3 border-b border-border px-4 py-2">
          {title && <h2 className="min-w-0 flex-1 truncate text-[13px] font-semibold">{title}</h2>}
          {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={padded ? "p-4" : ""}>{children}</div>
    </section>
  );
}

// 数を 1 つ見せるカード（品質と費用など）
export function Stat({ label, value, note }: { label: ReactNode; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-surface px-4 py-3">
      <div className="text-xs text-muted">{label}</div>
      <div className="mt-1 text-xl font-semibold tabular-nums">{value}</div>
      {note && <div className="mt-0.5 text-xs text-muted">{note}</div>}
    </div>
  );
}
