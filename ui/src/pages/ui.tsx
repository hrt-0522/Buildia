import type { ReactNode } from "react";

export function Title({ children, note }: { children: ReactNode; note?: ReactNode }) {
  return (
    <header className="mb-6">
      <h1 className="text-2xl font-bold">{children}</h1>
      {note && <p className="mt-1 text-sm text-slate-600">{note}</p>}
    </header>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mb-8">
      <h2 className="mb-3 text-base font-bold">{title}</h2>
      {children}
    </section>
  );
}

const TONE: Record<string, string> = {
  good: "bg-emerald-100 text-emerald-800",
  bad: "bg-rose-100 text-rose-800",
  wait: "bg-amber-100 text-amber-800",
  busy: "bg-sky-100 text-sky-800",
  plain: "bg-slate-100 text-slate-700",
};

export function Badge({ tone, children }: { tone: keyof typeof TONE; children: ReactNode }) {
  return <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-xs ${TONE[tone]}`}>{children}</span>;
}

export function Loading({ error }: { error: string | null }) {
  return <p className="text-sm text-slate-500">{error ? `読めませんでした：${error}` : "読んでいます…"}</p>;
}

export function verdictTone(verdict: string | null): keyof typeof TONE {
  if (verdict === "passed") return "good";
  if (verdict === "rate_limited") return "wait";
  if (verdict === null) return "busy";
  return "bad";
}
