import { type ReactNode, useMemo, useState } from "react";
import { EmptyState } from "./States";
import { Icon } from "./Icon";

// 表：列の見出しで並べ替え（aria-sort）、上の欄で絞り込み、行が無ければ空のとき
export type Column<T> = {
  key: string;
  label: string;
  render: (row: T) => ReactNode;
  sort?: (row: T) => string | number | null;
  align?: "left" | "right";
  width?: string;
  mono?: boolean;
  hideLabel?: boolean; // 見出しを読み上げだけにする（操作の列など）
};

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  rowTestId,
  search,
  searchLabel = "絞り込む",
  empty,
  initialSort,
  caption,
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  rowTestId?: (row: T) => string;
  search?: (row: T) => string;
  searchLabel?: string;
  empty: { title: string; text?: ReactNode };
  initialSort?: { key: string; dir: "asc" | "desc" };
  caption: string;
}) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState(initialSort ?? null);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    let out = q && search ? rows.filter((r) => search(r).toLowerCase().includes(q)) : rows;
    const col = sort && columns.find((c) => c.key === sort.key);
    if (sort && col?.sort) {
      const f = col.sort;
      out = [...out].sort((a, b) => {
        const x = f(a);
        const y = f(b);
        if (x === y) return 0;
        if (x === null) return 1;
        if (y === null) return -1;
        return (x < y ? -1 : 1) * (sort.dir === "asc" ? 1 : -1);
      });
    }
    return out;
  }, [rows, query, sort, columns, search]);

  if (rows.length === 0) return <EmptyState title={empty.title}>{empty.text}</EmptyState>;
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-surface">
      {search && (
        <div className="flex items-center gap-2 border-b border-border px-3 py-2">
          <Icon name="search" size={15} className="text-subtle" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label={searchLabel}
            placeholder={`${searchLabel}…`}
            className="min-w-0 flex-1 bg-transparent text-[13px] outline-none placeholder:text-subtle"
          />
          <span className="text-xs text-muted tabular-nums">
            {shown.length} / {rows.length}
          </span>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[13px]">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-border bg-surface-2 text-left text-xs text-muted">
              {columns.map((c) => {
                const dir = sort?.key === c.key ? sort.dir : null;
                return (
                  <th
                    key={c.key}
                    scope="col"
                    style={c.width ? { width: c.width } : undefined}
                    aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : undefined}
                    className={`px-3 py-2 font-medium whitespace-nowrap ${c.align === "right" ? "text-right" : ""}`}
                  >
                    {c.sort ? (
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 hover:text-fg"
                        onClick={() =>
                          setSort((s) => ({ key: c.key, dir: s?.key === c.key && s.dir === "asc" ? "desc" : "asc" }))
                        }
                      >
                        {c.label}
                        <span aria-hidden="true" className="text-[10px]">
                          {dir === "asc" ? "▲" : dir === "desc" ? "▼" : "↕"}
                        </span>
                      </button>
                    ) : c.hideLabel ? (
                      <span className="sr-only">{c.label}</span>
                    ) : (
                      c.label
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr
                key={rowKey(r)}
                data-testid={rowTestId?.(r)}
                className="border-b border-border last:border-b-0 hover:bg-surface-hover/60"
              >
                {columns.map((c) => (
                  <td
                    key={c.key}
                    className={`px-3 py-2 align-top ${c.align === "right" ? "text-right tabular-nums" : ""} ${c.mono ? "font-mono text-xs" : ""}`}
                  >
                    {c.render(r)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length === 0 && <p className="px-3 py-6 text-center text-[13px] text-muted">合うものがありません。</p>}
      </div>
    </div>
  );
}
