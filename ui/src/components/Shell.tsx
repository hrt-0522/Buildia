import { type ReactNode, useEffect, useRef, useState } from "react";
import { deleteJson, type Product, type Session, useLink } from "../lib/api";
import { rootApi } from "../lib/base";
import { isCurrent, isNarrowPage, type NavGroup, PRODUCT_NAV, pageLabel } from "../lib/nav";
import { Link, navigate } from "../lib/router";
import { SIDEBAR, useNarrow, useSidebar } from "../lib/sidebar";
import { setThemeChoice, type ThemeChoice, themeChoice } from "../lib/theme";
import { CountBadge } from "./Badge";
import { CommandPalette } from "./CommandPalette";
import { Icon, type IconName } from "./Icon";

// 画面の外枠（逆 L 字。docs/screens.md#principles）：左に移動のペイン、上にパンくず、残りを本文
export type ShellProps = {
  children: ReactNode;
  full: string;
  product: { name: string; title: string } | null;
  inner: string | null;
  products: Product[];
  session: Session | null;
  fleetAlive: boolean | null;
  failures: number;
};

export function Shell(props: ShellProps) {
  const { children, full, product, inner } = props;
  const side = useSidebar();
  const narrow = useNarrow();
  const [drawer, setDrawer] = useState(false);
  const [palette, setPalette] = useState(false);

  // 近道：⌘K / Ctrl+K でコマンドパレット、[ で左のペインをたたむ
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
        return;
      }
      const t = e.target as HTMLElement | null;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
      if (e.key === "[" && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) side.toggle();
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [side]);

  // 移ったら引き出しを閉じる
  useEffect(() => setDrawer(false), [full]);

  const collapsed = !narrow && side.collapsed;
  const width = collapsed ? SIDEBAR.collapsed : side.width;
  const wide = !isNarrowPage(full, inner ?? full);
  const nav = <Sidebar {...props} collapsed={collapsed} onPalette={() => setPalette(true)} onCollapse={side.toggle} narrow={narrow} />;

  return (
    <div className="flex min-h-screen bg-canvas text-fg">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2"
      >
        本文へ飛ぶ
      </a>
      {!narrow && (
        <>
          <aside
            id="sidebar"
            aria-label="移動"
            data-testid="sidebar"
            data-collapsed={collapsed ? "true" : "false"}
            style={{ width }}
            className="sticky top-0 h-screen shrink-0 overflow-hidden border-r border-border bg-sidebar"
          >
            {nav}
          </aside>
          <Splitter width={side.width} collapsed={collapsed} onWidth={side.setWidth} onToggle={side.toggle} />
        </>
      )}
      {narrow && drawer && <Drawer onClose={() => setDrawer(false)}>{nav}</Drawer>}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-border bg-canvas/90 px-4 backdrop-blur md:px-6">
          {narrow && (
            <button
              type="button"
              aria-label="メニューを開く"
              aria-expanded={drawer}
              aria-controls="drawer"
              onClick={() => setDrawer(true)}
              className="-ml-1 rounded-md p-1.5 text-muted hover:bg-surface-hover hover:text-fg"
            >
              <Icon name="menu" size={18} />
            </button>
          )}
          {!narrow && collapsed && (
            <button
              type="button"
              aria-label="左のペインを開く"
              title="左のペインを開く（[）"
              onClick={side.toggle}
              className="-ml-2 rounded-md p-1.5 text-muted hover:bg-surface-hover hover:text-fg"
            >
              <Icon name="panelLeft" size={17} />
            </button>
          )}
          <Breadcrumbs full={full} product={product} inner={inner} />
          {/* 左のペインに「移動…」が見えているときは出さない（同じものを 2 つ置かない） */}
          {(collapsed || narrow) && (
            <button
              type="button"
              onClick={() => setPalette(true)}
              className="ml-auto hidden items-center gap-2 rounded-md border border-border bg-surface px-2.5 py-1 text-xs text-muted hover:text-fg sm:inline-flex"
            >
              <Icon name="search" size={14} />
              移動…
              <kbd className="rounded border border-border px-1 font-sans text-[10px]">⌘K</kbd>
            </button>
          )}
        </header>
        <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 outline-none md:px-8">
          <div className={wide ? "mx-auto w-full max-w-[1600px]" : "mx-auto w-full max-w-3xl"}>{children}</div>
        </main>
      </div>
      <CommandPalette
        open={palette}
        onClose={() => setPalette(false)}
        product={product}
        products={props.products}
        admin={props.session?.scopes.includes("admin") === true}
      />
    </div>
  );
}

function Sidebar({
  full,
  product,
  inner,
  products,
  session,
  fleetAlive,
  failures,
  collapsed,
  narrow,
  onPalette,
  onCollapse,
}: ShellProps & { collapsed: boolean; narrow: boolean; onPalette: () => void; onCollapse: () => void }) {
  const waiting = product ? (products.find((p) => p.name === product.name)?.waiting ?? 0) : 0;
  const counts = { waiting, failures };
  const admin = session?.scopes.includes("admin") === true;
  const rootNav: NavGroup[] = [
    {
      title: "Buildia",
      question: "",
      items: [{ href: "/", label: "アプリの一覧", icon: "apps" }, ...(admin ? [{ href: "/keys", label: "鍵", icon: "key" as IconName }] : [])],
    },
  ];
  const groups = product ? PRODUCT_NAV : rootNav;
  const here = product ? inner : full;
  return (
    <div className="flex h-full flex-col">
      <div className={`flex items-center gap-1 px-2 pt-3 pb-2 ${collapsed ? "flex-col" : ""}`}>
        <ProductSwitcher product={product} products={products} collapsed={collapsed} />
        {!narrow && (
          <button
            type="button"
            onClick={onCollapse}
            aria-label={collapsed ? "左のペインを開く" : "左のペインをたたむ"}
            aria-expanded={!collapsed}
            aria-controls="sidebar"
            title={collapsed ? "開く（[）" : "たたむ（[）"}
            className="rounded-md p-1.5 text-muted hover:bg-surface-hover hover:text-fg"
          >
            <Icon name="panelLeft" size={16} />
          </button>
        )}
      </div>
      {!collapsed && (
        <div className="px-2 pb-2">
          <button
            type="button"
            onClick={onPalette}
            className="flex w-full items-center gap-2 rounded-md border border-border bg-surface px-2 py-1.5 text-left text-xs text-muted hover:text-fg"
          >
            <Icon name="search" size={14} />
            <span className="flex-1">移動…</span>
            <kbd className="rounded border border-border px-1 font-sans text-[10px]">⌘K</kbd>
          </button>
        </div>
      )}
      <nav aria-label="画面" className="min-h-0 flex-1 space-y-4 overflow-y-auto px-2 py-2">
        {groups.map((g) => (
          <div key={g.title || "top"} data-testid={`nav-${g.title || "top"}`}>
            {!collapsed && g.title && (
              <p className="px-2 pb-1 text-[11px] font-semibold tracking-wide text-subtle" title={g.question || undefined}>
                {g.title}
                {g.question && <span className="sr-only">（{g.question}）</span>}
              </p>
            )}
            <ol className="space-y-0.5">
              {g.items.map((n) => {
                const on = isCurrent(n.href, here);
                const count = n.count ? counts[n.count] : 0;
                return (
                  <li key={n.href}>
                    <Link
                      href={product ? n.href : n.href}
                      raw={!product}
                      aria-current={on ? "page" : undefined}
                      title={collapsed ? n.label : undefined}
                      className={`relative flex items-center gap-2 rounded-md px-2 py-1.5 text-[13px] ${collapsed ? "justify-center" : ""} ${
                        on ? "bg-surface font-medium text-fg shadow-sm ring-1 ring-border" : "text-muted hover:bg-surface-hover hover:text-fg"
                      }`}
                    >
                      <Icon name={n.icon} size={16} className={on ? "text-accent" : ""} />
                      <span className={collapsed ? "sr-only" : "truncate"}>{n.label}</span>
                      {!collapsed && n.count && <CountBadge count={count} tone={n.count === "failures" ? "bad" : "wait"} />}
                      {collapsed && count > 0 && <span aria-hidden="true" className="absolute top-1 right-1 size-2 rounded-full bg-bad" />}
                    </Link>
                  </li>
                );
              })}
            </ol>
          </div>
        ))}
      </nav>
      <Footer session={session} fleetAlive={fleetAlive} collapsed={collapsed} />
    </div>
  );
}

function ProductSwitcher({
  product,
  products,
  collapsed,
}: {
  product: { name: string; title: string } | null;
  products: Product[];
  collapsed: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const options = [{ name: "", title: "すべてのアプリ" }, ...products.map((p) => ({ name: p.name, title: p.title }))];
  useEffect(() => {
    if (!open) return;
    const on = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", on);
    return () => window.removeEventListener("mousedown", on);
  }, [open]);
  function choose(name: string) {
    setOpen(false);
    navigate(name ? `/p/${name}/` : "/", true);
  }
  return (
    <div ref={box} className="relative min-w-0 flex-1">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={collapsed ? `アプリを切り替える（今は ${product?.title ?? "すべてのアプリ"}）` : undefined}
        data-testid="current-product"
        onClick={() => {
          setActive(
            Math.max(
              0,
              options.findIndex((o) => o.name === (product?.name ?? "")),
            ),
          );
          setOpen((o) => !o);
        }}
        onKeyDown={(e) => {
          if (!open) return;
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(options.length - 1, a + 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(0, a - 1));
          } else if (e.key === "Enter") {
            e.preventDefault();
            choose(options[active]?.name ?? "");
          } else if (e.key === "Escape") setOpen(false);
        }}
        className={`flex w-full min-w-0 items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-surface-hover ${collapsed ? "justify-center" : ""}`}
      >
        <span
          aria-hidden="true"
          className="flex size-6 shrink-0 items-center justify-center rounded-md bg-accent text-[11px] font-bold text-accent-fg"
        >
          {(product?.title ?? "A").slice(0, 1)}
        </span>
        {!collapsed && (
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-semibold">{product?.title ?? "Buildia"}</span>
            <span className="block truncate font-mono text-[11px] text-muted">{product?.name ?? "すべてのアプリ"}</span>
          </span>
        )}
        {!collapsed && <Icon name="chevronDown" size={14} className="text-muted" />}
      </button>
      {open && (
        <ul
          role="listbox"
          aria-label="アプリ"
          className="absolute top-full left-0 z-40 mt-1 max-h-80 w-64 overflow-y-auto rounded-lg border border-border bg-surface p-1 shadow-lg"
        >
          {options.map((o, i) => (
            <li
              key={o.name || "all"}
              role="option"
              aria-selected={(product?.name ?? "") === o.name}
              onMouseEnter={() => setActive(i)}
              onClick={() => choose(o.name)}
              className={`flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-[13px] ${i === active ? "bg-surface-hover" : ""}`}
            >
              <Icon name={o.name ? "layers" : "apps"} size={14} className="text-muted" />
              <span className="min-w-0 flex-1 truncate">{o.title}</span>
              {(product?.name ?? "") === o.name && <Icon name="check" size={14} className="text-accent" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Footer({ session, fleetAlive, collapsed }: { session: Session | null; fleetAlive: boolean | null; collapsed: boolean }) {
  const link = useLink();
  const [theme, setTheme] = useState<ThemeChoice>(themeChoice());
  const next: Record<ThemeChoice, ThemeChoice> = { system: "light", light: "dark", dark: "system" };
  const label: Record<ThemeChoice, string> = { system: "OS に合わせる", light: "明るい", dark: "暗い" };
  const icon: Record<ThemeChoice, IconName> = { system: "monitor", light: "sun", dark: "moon" };
  async function logout() {
    await deleteJson(rootApi("/session")).catch(() => undefined);
    navigate("/login", true);
  }
  const status =
    link === "offline"
      ? { text: "つながっていません", tone: "bg-bad" }
      : fleetAlive === false
        ? { text: "ランナーは止まっている", tone: "bg-bad" }
        : { text: "ランナーは動いている", tone: "bg-good" };
  return (
    <div className={`space-y-1 border-t border-border px-2 py-2 ${collapsed ? "flex flex-col items-center" : ""}`}>
      {fleetAlive !== null && (
        <p data-testid="connection" className="flex items-center gap-2 px-2 py-1 text-xs text-muted" title={status.text}>
          <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${status.tone}`} />
          <span className={collapsed ? "sr-only" : "truncate"}>{status.text}</span>
        </p>
      )}
      <button
        type="button"
        onClick={() => {
          const t = next[theme];
          setTheme(t);
          setThemeChoice(t);
        }}
        title={`色：${label[theme]}`}
        aria-label={collapsed ? `色：${label[theme]}` : undefined}
        className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-xs text-muted hover:bg-surface-hover hover:text-fg"
      >
        <Icon name={icon[theme]} size={15} />
        {!collapsed && <span>色：{label[theme]}</span>}
      </button>
      {session && (
        <div className={`flex items-center gap-2 px-2 py-1 text-xs text-muted ${collapsed ? "flex-col" : ""}`}>
          {!collapsed && (
            <span className="min-w-0 flex-1 truncate" title={`鍵：${session.name}`}>
              鍵：{session.name}
            </span>
          )}
          <button
            type="button"
            onClick={() => void logout()}
            aria-label="ログアウト"
            title="ログアウト"
            className="rounded-md p-1 hover:bg-surface-hover hover:text-fg"
          >
            <Icon name="logout" size={15} />
          </button>
        </div>
      )}
    </div>
  );
}

// 区切り：WAI-ARIA の Window Splitter（←→ で 16px、Home・End、Enter でたたむ、ダブルクリックで既定の幅）
function Splitter({
  width,
  collapsed,
  onWidth,
  onToggle,
}: {
  width: number;
  collapsed: boolean;
  onWidth: (w: number) => void;
  onToggle: () => void;
}) {
  const [drag, setDrag] = useState(false);
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="左のペインの幅"
      aria-controls="sidebar"
      aria-valuenow={collapsed ? SIDEBAR.collapsed : width}
      aria-valuemin={collapsed ? SIDEBAR.collapsed : SIDEBAR.min}
      aria-valuemax={SIDEBAR.max}
      tabIndex={0}
      data-testid="splitter"
      onPointerDown={(e) => {
        e.preventDefault();
        (e.target as HTMLElement).setPointerCapture(e.pointerId);
        setDrag(true);
      }}
      onPointerMove={(e) => {
        if (drag) onWidth(e.clientX);
      }}
      onPointerUp={() => setDrag(false)}
      onDoubleClick={() => onWidth(SIDEBAR.initial)}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") onWidth(width - SIDEBAR.step);
        else if (e.key === "ArrowRight") onWidth(width + SIDEBAR.step);
        else if (e.key === "Home") onWidth(SIDEBAR.min);
        else if (e.key === "End") onWidth(SIDEBAR.max);
        else if (e.key === "Enter") onToggle();
        else return;
        e.preventDefault();
      }}
      className={`group sticky top-0 z-10 -ml-[3px] h-screen w-[6px] shrink-0 cursor-col-resize touch-none outline-none`}
    >
      <span
        aria-hidden="true"
        className={`mx-auto block h-full w-px transition-colors group-hover:w-[2px] group-hover:bg-accent group-focus-visible:w-[2px] group-focus-visible:bg-accent ${drag ? "w-[2px] bg-accent" : "bg-transparent"}`}
      />
    </div>
  );
}

// 狭い画面の引き出し。<dialog> の showModal で、Esc で閉じ、フォーカスを中に閉じ込める
function Drawer({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      id="drawer"
      aria-label="メニュー"
      data-testid="drawer"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
      className="m-0 h-full max-h-none w-[min(85vw,300px)] border-r border-border bg-sidebar p-0 text-fg shadow-lg"
    >
      <div className="relative h-full">
        <button
          type="button"
          aria-label="メニューを閉じる"
          onClick={onClose}
          className="absolute top-3 right-2 z-10 rounded-md p-1.5 text-muted hover:bg-surface-hover hover:text-fg"
        >
          <Icon name="x" size={16} />
        </button>
        {children}
      </div>
    </dialog>
  );
}

function Breadcrumbs({ full, product, inner }: { full: string; product: { name: string; title: string } | null; inner: string | null }) {
  const crumbs: { label: string; href?: string }[] = [];
  if (product) {
    crumbs.push({ label: "アプリの一覧", href: "/" });
    const label = pageLabel(inner ?? "/");
    crumbs.push({ label: product.title, href: inner === "/" ? undefined : `/p/${product.name}/` });
    if (inner !== "/" && label) {
      const top = inner?.split("/").slice(0, 2).join("/") ?? "";
      const deeper = (inner ?? "").split("/").length > 2;
      crumbs.push({ label, href: deeper ? `/p/${product.name}${top}` : undefined });
      if (deeper) crumbs.push({ label: decodeURIComponent((inner ?? "").split("/").slice(2).join("/")) });
    }
  } else if (full === "/keys") {
    crumbs.push({ label: "アプリの一覧", href: "/" }, { label: "鍵" });
  } else if (full === "/") {
    crumbs.push({ label: "アプリの一覧" });
  }
  return (
    <nav aria-label="今いる場所" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-1 text-[13px]">
        {crumbs.map((c, i) => (
          <li key={`${c.label}-${i}`} className="flex min-w-0 items-center gap-1">
            {i > 0 && <Icon name="chevronRight" size={13} className="text-subtle" />}
            {c.href ? (
              <Link href={c.href} raw className="truncate text-muted hover:text-fg">
                {c.label}
              </Link>
            ) : (
              <span aria-current="page" className="truncate font-medium">
                {c.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
