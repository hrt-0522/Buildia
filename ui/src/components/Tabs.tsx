import { type KeyboardEvent, type ReactNode, useId, useState } from "react";

// 詳細の画面のタブ（WAI-ARIA の Tabs の形。←→ で移る）。タブは同じ資源の別の見方だけに使い、ほかの画面への案内にしない（ADR 0108）
export function Tabs({ tabs, label }: { tabs: { key: string; label: string; body: ReactNode }[]; label: string }) {
  const [current, setCurrent] = useState(tabs[0]?.key ?? "");
  const id = useId();
  const index = Math.max(0, tabs.findIndex((t) => t.key === current));
  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (step === 0) return;
    e.preventDefault();
    const next = tabs[(index + step + tabs.length) % tabs.length]!;
    setCurrent(next.key);
    document.getElementById(`${id}-tab-${next.key}`)?.focus();
  }
  return (
    <div>
      <div role="tablist" aria-label={label} onKeyDown={onKey} className="mb-4 flex gap-1 overflow-x-auto border-b border-border">
        {tabs.map((t) => {
          const on = t.key === tabs[index]?.key;
          return (
            <button
              key={t.key}
              id={`${id}-tab-${t.key}`}
              type="button"
              role="tab"
              aria-selected={on}
              aria-controls={`${id}-panel-${t.key}`}
              tabIndex={on ? 0 : -1}
              onClick={() => setCurrent(t.key)}
              className={`-mb-px border-b-2 px-3 py-2 text-[13px] whitespace-nowrap ${
                on ? "border-accent font-medium text-fg" : "border-transparent text-muted hover:text-fg"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>
      {tabs.map((t) =>
        t.key === tabs[index]?.key ? (
          <div key={t.key} id={`${id}-panel-${t.key}`} role="tabpanel" aria-labelledby={`${id}-tab-${t.key}`} tabIndex={0}>
            {t.body}
          </div>
        ) : null,
      )}
    </div>
  );
}
