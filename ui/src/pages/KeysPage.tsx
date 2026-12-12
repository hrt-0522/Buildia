import { type FormEvent, useState } from "react";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { type Column, DataTable } from "../components/DataTable";
import { ConfirmDialog } from "../components/Dialog";
import { TextField } from "../components/Field";
import { Icon } from "../components/Icon";
import { useToast } from "../components/Toast";
import { type ApiKey, type ApiKeyCreated, deleteJson, postJson, refreshAll, type Session, useRootApi, useRootList } from "../lib/api";
import { rootApi } from "../lib/base";
import { dateTime } from "../lib/format";
import { Badge, Loading, Title } from "./ui";

// 鍵（admin。#174、docs/screens.md#items）：入口ごとの鍵の一覧・作る・取り消す。鍵そのものは作ったときに一度だけ見せる
type Entry = ApiKey["entry"];
type Scope = ApiKey["scopes"][number];
const ENTRY: Record<Entry, string> = { screen: "画面", cli: "CLI", mcp: "MCP" };
const DEFAULT_SCOPES: Record<Entry, Scope[]> = {
  screen: ["read", "operate", "admin"],
  cli: ["read", "operate"],
  mcp: ["read", "operate"],
};
const SCOPE: Record<Scope, string> = { read: "読む", operate: "動かす", admin: "本番の設定と鍵" };

export function KeysPage() {
  const keys = useRootList<ApiKey>(rootApi("/keys"));
  const session = useRootApi<Session>(rootApi("/session"));
  const [revoking, setRevoking] = useState<ApiKey | null>(null);
  const [made, setMade] = useState<ApiKeyCreated | null>(null);
  const toast = useToast();
  if (!keys.data || !session.data) return <Loading error={keys.error ?? session.error} />;
  const mine = session.data.name;

  async function revoke() {
    if (!revoking) return;
    try {
      await deleteJson(rootApi(`/keys/${revoking.key_id}`));
      toast("good", `${revoking.name} の鍵を取り消しました。`);
      refreshAll();
    } catch (err) {
      toast("bad", `取り消せませんでした：${String(err)}`);
    } finally {
      setRevoking(null);
    }
  }

  const columns: Column<ApiKey>[] = [
    {
      key: "name",
      label: "名前",
      sort: (k) => k.name,
      render: (k) => (
        <span className={k.revoked_at ? "text-muted line-through" : "font-medium"}>
          {k.name}
          <span className="ml-2 font-mono text-[11px] text-muted no-underline">{k.key_id}</span>
        </span>
      ),
    },
    { key: "entry", label: "入口", sort: (k) => k.entry, render: (k) => ENTRY[k.entry] },
    { key: "scopes", label: "範囲", render: (k) => k.scopes.map((s) => SCOPE[s]).join("・") },
    { key: "created", label: "作った", align: "right", sort: (k) => k.created_at, render: (k) => dateTime(k.created_at) },
    { key: "used", label: "最後に使った", align: "right", sort: (k) => k.last_used_at, render: (k) => dateTime(k.last_used_at) },
    {
      key: "state",
      label: "状態",
      sort: (k) => (k.revoked_at ? 1 : 0),
      render: (k) => (k.revoked_at ? <Badge tone="plain">取り消し済み</Badge> : <Badge tone="good">有効</Badge>),
    },
    {
      key: "act",
      label: "操作", hideLabel: true,
      align: "right",
      render: (k) =>
        k.revoked_at === null && (
          <Button size="sm" variant="ghost" onClick={() => setRevoking(k)}>
            取り消す
          </Button>
        ),
    },
  ];
  return (
    <>
      <Title note="鍵は入口（画面・CLI・MCP）ごとに出します。サーバーは鍵のハッシュだけを持ち、鍵そのものは作ったときに一度だけ見られます。">
        鍵
      </Title>
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <DataTable
          caption="鍵の一覧"
          rows={keys.data}
          columns={columns}
          rowKey={(k) => k.key_id}
          rowTestId={(k) => `key-${k.key_id}`}
          search={(k) => `${k.name} ${k.key_id} ${ENTRY[k.entry]}`}
          searchLabel="名前で絞り込む"
          empty={{ title: "鍵はまだありません" }}
        />
        <div className="space-y-6">
          {made ? <Made made={made} onDone={() => setMade(null)} /> : <NewKey onMade={setMade} />}
        </div>
      </div>
      <ConfirmDialog
        open={revoking !== null}
        title="この鍵を取り消しますか"
        confirm="取り消す"
        variant="danger"
        onClose={() => setRevoking(null)}
        onConfirm={revoke}
      >
        {revoking && (
          <>
            「{revoking.name}」（{ENTRY[revoking.entry]}）を使っている入口は、すぐに入れなくなります。元に戻せません。
            {revoking.name === mine && " 今この画面で使っている鍵と同じ名前です。今使っている鍵そのものは取り消せません。"}
          </>
        )}
      </ConfirmDialog>
    </>
  );
}

function NewKey({ onMade }: { onMade: (k: ApiKeyCreated) => void }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [entry, setEntry] = useState<Entry>("mcp");
  const [scopes, setScopes] = useState<Scope[]>(DEFAULT_SCOPES.mcp);
  const [busy, setBusy] = useState(false);
  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const made = await postJson<ApiKeyCreated>(rootApi("/keys"), { name: name.trim(), entry, scopes });
      onMade(made);
      setName("");
      refreshAll();
    } catch (err) {
      toast("bad", `作れませんでした：${String(err)}`);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title="鍵を作る">
      <form onSubmit={create} className="space-y-4" aria-label="鍵を作る">
        <TextField
          label="名前"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          maxLength={80}
          placeholder="Claude Code"
          hint="入口の名前。人の名前やメールは書かない。操作の記録に残ります。"
        />
        <fieldset className="grid gap-1.5">
          <legend className="mb-1 text-[13px] font-medium">入口</legend>
          <div className="flex gap-2">
            {(Object.keys(ENTRY) as Entry[]).map((e) => (
              <label
                key={e}
                className={`flex cursor-pointer items-center gap-1.5 rounded-md border px-3 py-1.5 text-[13px] ${entry === e ? "border-accent bg-accent-soft" : "border-border-strong"}`}
              >
                <input
                  type="radio"
                  name="entry"
                  value={e}
                  checked={entry === e}
                  onChange={() => {
                    setEntry(e);
                    setScopes(DEFAULT_SCOPES[e]);
                  }}
                  className="accent-[var(--accent)]"
                />
                {ENTRY[e]}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset className="grid gap-1.5">
          <legend className="mb-1 text-[13px] font-medium">範囲</legend>
          {(Object.keys(SCOPE) as Scope[]).map((s) => (
            <label key={s} className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={scopes.includes(s)}
                onChange={(ev) => setScopes((cur) => (ev.target.checked ? [...cur, s] : cur.filter((x) => x !== s)))}
                className="accent-[var(--accent)]"
              />
              {SCOPE[s]}
              <span className="font-mono text-[11px] text-muted">{s}</span>
            </label>
          ))}
          {entry === "mcp" && scopes.includes("admin") && (
            <p className="text-xs text-wait">MCP は admin の道具を出しません。admin を付けても使えません。</p>
          )}
        </fieldset>
        <Button type="submit" variant="primary" icon="plus" busy={busy} disabled={!name.trim() || scopes.length === 0}>
          鍵を作る
        </Button>
      </form>
    </Card>
  );
}

function Made({ made, onDone }: { made: ApiKeyCreated; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  const origin = window.location.origin;
  const howto =
    made.key.entry === "mcp"
      ? `claude mcp add application-creator -e APPLICATION_CREATOR_KEY=${made.secret} -e APPLICATION_CREATOR_URL=${origin} -- uv run --directory ~/Private/Tech/Dev/baton python -m application_creator.client.mcp`
      : made.key.entry === "cli"
        ? `export APPLICATION_CREATOR_URL=${origin}\nexport APPLICATION_CREATOR_KEY=${made.secret}\nuv run application-creator list-products`
        : `${origin}/login#${made.secret}`;
  return (
    <Card title="鍵を作りました" data-testid="made-key">
      <p className="flex items-start gap-2 text-[13px]">
        <Icon name="alert" size={16} className="mt-0.5 text-wait" />
        鍵そのものは、今しか見られません。すぐに写してください。
      </p>
      <div className="mt-3 flex items-center gap-2">
        <code data-testid="secret" className="min-w-0 flex-1 truncate rounded-md bg-surface-2 px-2 py-1.5 font-mono text-xs">
          {made.secret}
        </code>
        <Button
          size="sm"
          icon={copied ? "check" : "copy"}
          onClick={() => {
            void navigator.clipboard?.writeText(made.secret).then(() => setCopied(true));
          }}
        >
          {copied ? "写した" : "写す"}
        </Button>
      </div>
      <p className="mt-4 text-xs font-medium text-muted">{made.key.entry === "screen" ? "ログインの URL" : "使い方"}</p>
      <pre className="mt-1 overflow-x-auto rounded-md bg-code-bg p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-all text-code-fg">
        {howto}
      </pre>
      <Button className="mt-4" onClick={onDone}>
        閉じる
      </Button>
    </Card>
  );
}
