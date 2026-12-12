import { useEffect, useMemo, useRef, useState } from "react";
import type { Product } from "../lib/api";
import { PRODUCT_NAV } from "../lib/nav";
import { navigate } from "../lib/router";
import { Icon, type IconName } from "./Icon";

// コマンドパレット（⌘K / Ctrl+K）：画面とアプリを、打った文字で絞って選ぶ。↑↓ と Enter、Esc で閉じる
type Item = { id: string; label: string; hint: string; icon: IconName; href: string };

export function CommandPalette({
  open,
  onClose,
  product,
  products,
  admin,
}: {
  open: boolean;
  onClose: () => void;
  product: { name: string; title: string } | null;
  products: Product[];
  admin: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const items = useMemo<Item[]>(() => {
    const out: Item[] = [];
    if (product)
      for (const g of PRODUCT_NAV)
        for (const i of g.items)
          out.push({ id: `p${i.href}`, label: i.label, hint: `${product.title} · ${g.title}`, icon: i.icon, href: `/p/${product.name}${i.href}` });
    out.push({ id: "apps", label: "アプリの一覧", hint: "Application Creator", icon: "apps", href: "/" });
    if (admin) out.push({ id: "keys", label: "鍵", hint: "Application Creator", icon: "key", href: "/keys" });
    for (const p of products)
      out.push({ id: `a-${p.name}`, label: p.title, hint: `アプリ · ${p.name}`, icon: "layers", href: `/p/${p.name}/` });
    return out;
  }, [product, products, admin]);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? items.filter((i) => `${i.label} ${i.hint}`.toLowerCase().includes(q)) : items;
  }, [items, query]);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      setQuery("");
      setActive(0);
      d.showModal();
    }
    if (!open && d.open) d.close();
  }, [open]);

  function go(item: Item | undefined) {
    if (!item) return;
    onClose();
    navigate(item.href, true);
  }

  return (
    <dialog
      ref={ref}
      aria-label="移動"
      data-testid="palette"
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
      className="mx-auto mt-[12vh] w-[min(92vw,560px)] rounded-xl border border-border bg-surface p-0 text-fg shadow-lg"
    >
      {open && (
        <div>
          <div className="flex items-center gap-2 border-b border-border px-3">
            <Icon name="search" size={16} className="text-muted" />
            <input
              autoFocus
              role="combobox"
              aria-expanded="true"
              aria-controls="palette-list"
              aria-activedescendant={shown[active] ? `palette-${shown[active].id}` : undefined}
              aria-label="画面かアプリの名前"
              placeholder="画面かアプリの名前…"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setActive(0);
              }}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setActive((a) => Math.min(shown.length - 1, a + 1));
                } else if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setActive((a) => Math.max(0, a - 1));
                } else if (e.key === "Enter") {
                  e.preventDefault();
                  go(shown[active]);
                }
              }}
              className="h-11 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-subtle"
            />
            <kbd className="rounded border border-border px-1 text-[10px] text-muted">Esc</kbd>
          </div>
          <ul id="palette-list" role="listbox" aria-label="行き先" className="max-h-80 overflow-y-auto p-1">
            {shown.length === 0 && <li className="px-3 py-6 text-center text-[13px] text-muted">合うものがありません。</li>}
            {shown.map((i, n) => (
              <li
                key={i.id}
                id={`palette-${i.id}`}
                role="option"
                aria-selected={n === active}
                onMouseEnter={() => setActive(n)}
                onClick={() => go(i)}
                className={`flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-[13px] ${n === active ? "bg-accent-soft" : ""}`}
              >
                <Icon name={i.icon} size={15} className="text-muted" />
                <span className="min-w-0 flex-1 truncate">{i.label}</span>
                <span className="truncate text-xs text-muted">{i.hint}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </dialog>
  );
}
