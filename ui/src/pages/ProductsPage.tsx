import { type FormEvent, useEffect, useState } from "react";
import { type Products, postJson } from "../lib/api";
import { Link } from "../lib/router";
import { Badge, Section, Title } from "./ui";

// アプリの一覧と、新しいアプリ（M8）。作っている間は数秒ごとに読み直す
export function useProducts(): { data: Products | null; missing: boolean; error: string | null; reload: () => void } {
  const [state, setState] = useState<{ data: Products | null; missing: boolean; error: string | null }>({
    data: null,
    missing: false,
    error: null,
  });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    fetch("/api/products")
      .then(async (res) => {
        if (res.status === 404) return alive && setState({ data: null, missing: true, error: null });
        if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
        const data = (await res.json()) as Products;
        if (alive) setState({ data, missing: false, error: null });
      })
      .catch((e: unknown) => alive && setState((s) => ({ ...s, error: String(e) })));
    const timer = window.setTimeout(() => setTick((t) => t + 1), 5000);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}

export function ProductsPage({ data, reload }: { data: Products; reload: () => void }) {
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [note, setNote] = useState<string | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setNote("送っています…");
    try {
      await postJson("/api/products", { name, title });
      setNote(null);
      setName("");
      setTitle("");
      reload();
    } catch (err) {
      setNote(`作れませんでした：${String(err)}`);
    }
  }

  return (
    <>
      <Title note="アプリを選ぶと、そのアプリの要求定義・進み具合・記録が見られます。新しいアプリは、名前と題を入れると GitHub にリポジトリを作り、要求定義から始められます。">
        アプリ
      </Title>
      <p className="mb-4 text-sm">
        {data.fleet_alive ? <Badge tone="good">ランナーは動いている</Badge> : <Badge tone="bad">ランナーは止まっている</Badge>}
      </p>
      <Section title="アプリの一覧">
        {data.products.length === 0 && data.creating.length === 0 ? (
          <p className="text-sm text-slate-600">まだアプリはありません。下から作れます。</p>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {data.products.map((p) => (
              <li key={p.name} data-testid={`product-${p.name}`} className="rounded border border-slate-200 bg-white p-4">
                <Link href={`/p/${p.name}/`} className="font-bold text-sky-700 underline">
                  {p.title}
                </Link>
                <p className="mt-1 font-mono text-xs text-slate-500">{p.name}</p>
                <p className="mt-2 flex flex-wrap gap-2 text-xs text-slate-600">
                  <span>タスク {p.tasks}</span>
                  <span>終わった {p.done}</span>
                  {p.running > 0 && <Badge tone="busy">動いている {p.running}</Badge>}
                  {p.waiting > 0 && <Badge tone="wait">確認待ち {p.waiting}</Badge>}
                </p>
                <p className="mt-2 flex gap-3 text-xs">
                  <Link href={`/p/${p.name}/interviews`} className="text-sky-700 underline">
                    要求定義（仕様を変える・機能を足す）
                  </Link>
                  {p.repo_url && (
                    <a href={p.repo_url} className="text-sky-700 underline" target="_blank" rel="noreferrer">
                      GitHub
                    </a>
                  )}
                </p>
              </li>
            ))}
            {data.creating.map((c) => (
              <li key={c.name} data-testid={`creating-${c.name}`} className="rounded border border-dashed border-slate-300 bg-white p-4">
                <p className="font-bold">{c.title}</p>
                <p className="mt-1 font-mono text-xs text-slate-500">{c.name}</p>
                <p className="mt-2">
                  <Badge tone="busy">リポジトリを作っています</Badge>
                </p>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="新しいアプリ">
        <form onSubmit={create} className="grid max-w-xl gap-3 rounded border border-slate-200 bg-white p-4">
          <label className="grid gap-1 text-sm">
            <span>名前（英小文字・数字・ハイフン）</span>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              pattern="[a-z0-9][a-z0-9\-]{0,38}[a-z0-9]"
              placeholder="lightcycle-game"
              className="rounded border border-slate-300 px-2 py-1 font-mono"
            />
          </label>
          <label className="grid gap-1 text-sm">
            <span>題</span>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
              maxLength={80}
              placeholder="光のバイクのネット対戦"
              className="rounded border border-slate-300 px-2 py-1"
            />
          </label>
          <div className="flex items-center gap-3">
            <button type="submit" className="rounded bg-slate-900 px-3 py-1.5 text-sm text-white">
              新しいアプリを作る
            </button>
            {note && <span className="text-sm text-slate-600">{note}</span>}
          </div>
          <p className="text-xs text-slate-500">名前は GitHub のリポジトリの名前になります（private で作ります）。</p>
        </form>
      </Section>
    </>
  );
}
