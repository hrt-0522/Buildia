import { type FormEvent, useEffect, useState } from "react";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ConfirmDialog } from "../components/Dialog";
import { Switch, TextField } from "../components/Field";
import { useToast } from "../components/Toast";
import { patchJson, postJson, type ProductDetail, type ProductSettings, refreshAll, useApi } from "../lib/api";
import { api } from "../lib/base";
import { clock } from "../lib/format";
import { Badge, Loading, Title } from "./ui";

// アプリの設定（#174、docs/screens.md#items）。変えた項目だけを PATCH で送る
export function SettingsPage() {
  const settings = useApi<ProductSettings>("/settings");
  const product = useApi<ProductDetail>("");
  if (!settings.data || !product.data) return <Loading error={settings.error ?? product.error} />;
  return <SettingsForm saved={settings.data} product={product.data} />;
}

function SettingsForm({ saved, product }: { saved: ProductSettings; product: ProductDetail }) {
  const toast = useToast();
  const [title, setTitle] = useState(saved.title);
  const [dependabot, setDependabot] = useState(saved.dependabot);
  const [limit, setLimit] = useState(String(saved.daily_limit));
  const [busy, setBusy] = useState(false);
  const [pausing, setPausing] = useState(false);
  useEffect(() => {
    setTitle(saved.title);
    setDependabot(saved.dependabot);
    setLimit(String(saved.daily_limit));
  }, [saved]);
  const limitNumber = Number(limit);
  const limitOk = /^\d+$/.test(limit) && limitNumber >= 0 && limitNumber <= 100;
  const change: Partial<ProductSettings> = {};
  if (title.trim() !== saved.title) change.title = title.trim();
  if (dependabot !== saved.dependabot) change.dependabot = dependabot;
  if (limitOk && limitNumber !== saved.daily_limit) change.daily_limit = limitNumber;
  const dirty = Object.keys(change).length > 0;

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!dirty || !limitOk || !title.trim()) return;
    setBusy(true);
    try {
      await patchJson<ProductSettings>(api("/settings"), change);
      toast("good", "設定を保存しました。ランナーは次に Issue と PR を見るときに読み直します。");
      refreshAll();
    } catch (err) {
      toast("bad", `保存できませんでした：${String(err)}`);
    } finally {
      setBusy(false);
    }
  }

  async function togglePause() {
    const paused = product.paused !== null;
    try {
      await postJson(api(paused ? "/resume" : "/pause"), {});
      toast("good", paused ? "自動の仕事を動かしました。" : "自動の仕事を止めました。");
      refreshAll();
    } catch (err) {
      toast("bad", `切り替えられませんでした：${String(err)}`);
    } finally {
      setPausing(false);
    }
  }

  return (
    <>
      <Title note="このアプリの自動の仕事を、どこまで許すか。CLI（update-product-settings）と MCP からも同じことができます。">
        アプリの設定
      </Title>
      <form onSubmit={save} className="space-y-6" aria-label="アプリの設定">
        <Card title="基本">
          <TextField label="題" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={80} />
        </Card>
        <Card title="自動の仕事">
          <div className="space-y-5">
            <Switch
              label="Dependabot の PR を扱う"
              hint="CI が通ればマージし、落ちたら改善項目にします。取り込んだリポジトリは、既定で扱いません。"
              checked={dependabot}
              onChange={setDependabot}
            />
            <TextField
              label="1 日の上限"
              type="number"
              inputMode="numeric"
              min={0}
              max={100}
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
              aria-invalid={!limitOk}
              hint={
                limitOk
                  ? "24 時間に自動で始める直しと、Dependabot のマージの数（0〜100）。0 なら自動で始めません。"
                  : "0〜100 の整数を入れてください。"
              }
            />
          </div>
        </Card>
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" busy={busy} disabled={!dirty || !limitOk || !title.trim()}>
            保存する
          </Button>
          {dirty && <span className="text-xs text-muted">保存していない変更があります</span>}
        </div>
      </form>
      <div className="mt-8">
        <Card title="止めるスイッチ" data-testid="pause-card">
          <div className="flex flex-wrap items-center gap-3">
            {product.paused ? <Badge tone="bad">止めている</Badge> : <Badge tone="good">動いている</Badge>}
            {product.paused && (
              <span className="text-[13px] text-muted">
                {product.paused.reason}（{clock(product.paused.at)}）
              </span>
            )}
            <Button className="ml-auto" variant={product.paused ? "secondary" : "danger"} onClick={() => setPausing(true)}>
              {product.paused ? "自動の仕事を動かす" : "自動の仕事を止める"}
            </Button>
          </div>
        </Card>
      </div>
      <ConfirmDialog
        open={pausing}
        title={product.paused ? "自動の仕事を動かしますか" : "自動の仕事を止めますか"}
        confirm={product.paused ? "動かす" : "止める"}
        variant={product.paused ? "primary" : "danger"}
        onClose={() => setPausing(false)}
        onConfirm={togglePause}
      >
        {product.paused
          ? "Issue と PR をまた見始めます。"
          : "このアプリの Issue も PR も見なくなります。動いている実行は、終わるまで待ってから止まります。あとで戻せます。"}
      </ConfirmDialog>
    </>
  );
}
