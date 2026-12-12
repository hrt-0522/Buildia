import { type FormEvent, useEffect, useState } from "react";
import { type Fleet, getAll, getJson, type Product, postJson } from "../lib/api";
import { rootApi } from "../lib/base";

export type Products = { products: Product[]; creating: Fleet["creating"]; fleet_alive: boolean };
import { Link } from "../lib/router";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ConfirmDialog } from "../components/Dialog";
import { TextField } from "../components/Field";
import { EmptyState } from "../components/States";
import { useToast } from "../components/Toast";
import { Badge, LINK, Title } from "./ui";

// アプリの一覧と、新しいアプリ（M8）。作っている間は数秒ごとに読み直す
export function useProducts(enabled = true): { data: Products | null; error: string | null; reload: () => void } {
  const [state, setState] = useState<{ data: Products | null; error: string | null }>({ data: null, error: null });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    Promise.all([getAll<Product>(rootApi("/products")), getJson<Fleet>(rootApi("/fleet"))])
      .then(([products, fleet]) => {
        const data = { products, creating: fleet.creating, fleet_alive: fleet.alive };
        if (alive) setState({ data, error: null });
      })
      .catch((e: unknown) => alive && setState((s) => ({ ...s, error: String(e) })));
    const timer = window.setTimeout(() => setTick((t) => t + 1), 5000);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [tick, enabled]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}

export function ProductsPage({ data, reload }: { data: Products; reload: () => void }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [repo, setRepo] = useState("");
  const [busy, setBusy] = useState<"create" | "adopt" | null>(null);
  const [error, setError] = useState<{ create?: string; adopt?: string }>({});
  const [pausing, setPausing] = useState<Product | null>(null);

  async function adopt(e: FormEvent) {
    e.preventDefault();
    setBusy("adopt");
    setError({});
    try {
      await postJson(rootApi("/adoptions"), { repo });
      toast("good", `${repo} を取り込み始めました`);
      setRepo("");
      reload();
    } catch (err) {
      setError({ adopt: `取り込めませんでした：${String(err)}` });
    } finally {
      setBusy(null);
    }
  }

  async function setPaused(p: Product, pause: boolean) {
    try {
      await postJson(rootApi(`/products/${p.name}/${pause ? "pause" : "resume"}`), {});
      toast("good", pause ? `${p.title} の自動の仕事を止めました` : `${p.title} の自動の仕事を動かしました`);
      reload();
    } catch (err) {
      toast("bad", `変えられませんでした：${String(err)}`);
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy("create");
    setError({});
    try {
      await postJson(rootApi("/products"), { name, title });
      toast("good", `${title} を作り始めました`);
      setName("");
      setTitle("");
      reload();
    } catch (err) {
      setError({ create: `作れませんでした：${String(err)}` });
    } finally {
      setBusy(null);
    }
  }

  const empty = data.products.length === 0 && data.creating.length === 0;
  return (
    <>
      <Title
        note="アプリを選ぶと、そのアプリの要求定義・進み具合・記録が見られます。"
        actions={data.fleet_alive ? <Badge tone="good">ランナーは動いている</Badge> : <Badge tone="bad">ランナーは止まっている</Badge>}
      >
        アプリ
      </Title>
      {empty ? (
        <EmptyState icon="apps" title="まだアプリはありません">
          下の「新しいアプリ」から作るか、既存のリポジトリを取り込めます。
        </EmptyState>
      ) : (
        <ul className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(18rem,1fr))]" aria-label="アプリの一覧">
          {data.products.map((p) => (
            <li
              key={p.name}
              data-testid={`product-${p.name}`}
              className="flex flex-col rounded-lg border border-border bg-surface p-4 transition-colors hover:border-border-strong"
            >
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <Link href={`/p/${p.name}/`} className="block truncate font-semibold text-fg hover:text-accent">
                    {p.title}
                  </Link>
                  <p className="mt-0.5 truncate font-mono text-xs text-muted">{p.name}</p>
                </div>
                {p.paused ? <Badge tone="bad">止めている</Badge> : p.running > 0 ? <Badge tone="busy">動いている {p.running}</Badge> : null}
              </div>
              <dl className="mt-3 flex gap-4 text-xs">
                <div>
                  <dt className="text-muted">タスク</dt>
                  <dd className="font-semibold tabular-nums">{p.tasks}</dd>
                </div>
                <div>
                  <dt className="text-muted">終わった</dt>
                  <dd className="font-semibold tabular-nums">{p.done}</dd>
                </div>
                <div>
                  <dt className="text-muted">確認待ち</dt>
                  <dd className={`font-semibold tabular-nums ${p.waiting > 0 ? "text-wait" : ""}`}>{p.waiting}</dd>
                </div>
              </dl>
              {p.paused && <p className="mt-2 text-xs text-muted">{p.paused.reason}</p>}
              {p.adopted && (
                <p className="mt-2">
                  <Badge tone="good">取り込んだリポジトリ</Badge>
                </p>
              )}
              <div className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-2 pt-4 text-xs">
                <Link href={`/p/${p.name}/interviews`} className={LINK}>
                  要求定義（仕様を変える・機能を足す）
                </Link>
                {p.repo_url && (
                  <a href={p.repo_url} className={LINK} target="_blank" rel="noreferrer">
                    GitHub
                  </a>
                )}
                <span className="ml-auto">
                  {p.paused ? (
                    <Button size="sm" icon="play" onClick={() => void setPaused(p, false)}>
                      自動の仕事を動かす
                    </Button>
                  ) : (
                    <Button size="sm" icon="pause" onClick={() => setPausing(p)}>
                      自動の仕事を止める
                    </Button>
                  )}
                </span>
              </div>
            </li>
          ))}
          {data.creating.map((c) => (
            <li key={c.name} data-testid={`creating-${c.name}`} className="rounded-lg border border-dashed border-border-strong bg-surface p-4">
              <p className="font-semibold">{c.title}</p>
              <p className="mt-0.5 font-mono text-xs text-muted">{c.name}</p>
              <p className="mt-3">
                <Badge tone="busy">{c.adopt ? "取り込んでいます" : "リポジトリを作っています"}</Badge>
              </p>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-8 grid gap-4 lg:grid-cols-2">
        <Card title="新しいアプリ">
          <form onSubmit={create} className="grid gap-3">
            <TextField
              label="名前（英小文字・数字・ハイフン）"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              pattern="[a-z0-9][a-z0-9\-]{0,38}[a-z0-9]"
              placeholder="lightcycle-game"
              mono
              hint="GitHub のリポジトリの名前になります（private で作ります）。"
            />
            <TextField
              label="題"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
              maxLength={80}
              placeholder="光のバイクのネット対戦"
            />
            {error.create && (
              <p role="alert" className="text-[13px] text-bad">
                {error.create}
              </p>
            )}
            <div>
              <Button type="submit" variant="primary" icon="plus" busy={busy === "create"}>
                新しいアプリを作る
              </Button>
            </div>
          </form>
        </Card>
        <Card title="既存のリポジトリを取り込む">
          <form onSubmit={adopt} className="grid gap-3">
            <TextField
              label="取り込むリポジトリ（owner/名前）"
              value={repo}
              onChange={(e) => setRepo(e.target.value)}
              required
              pattern="[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+"
              placeholder="hrt-0522/my-tool"
              mono
              hint={
                <>
                  取り込むと、テストの動かし方などを書いた PR が自動で作られ、マージされます。そのあと、ラベル
                  <code className="mx-1 font-mono">application-creator</code>を付けた Issue を自動で実装します。
                </>
              }
            />
            {error.adopt && (
              <p role="alert" className="text-[13px] text-bad">
                {error.adopt}
              </p>
            )}
            <div>
              <Button type="submit" icon="github" busy={busy === "adopt"}>
                取り込む
              </Button>
            </div>
          </form>
        </Card>
      </div>
      <ConfirmDialog
        open={pausing !== null}
        title="自動の仕事を止めますか"
        confirm="止める"
        variant="danger"
        onClose={() => setPausing(null)}
        onConfirm={async () => {
          if (pausing) await setPaused(pausing, true);
          setPausing(null);
        }}
      >
        {pausing?.title} の自動の仕事を止めます。止めている間は Issue も PR も見ません。動いている途中の実行は、終わるまで待ちます。あとから「自動の仕事を動かす」で戻せます。
      </ConfirmDialog>
    </>
  );
}
