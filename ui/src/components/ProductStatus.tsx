import { useState } from "react";
import { api } from "../lib/base";
import { type Overview, postJson, type ProductDetail, refreshAll, useApi } from "../lib/api";
import { clock } from "../lib/format";
import { Button } from "./Button";
import { ConfirmDialog } from "./Dialog";
import { useToast } from "./Toast";

// アプリの中のどの画面にも出す上の帯：ランナーが動いているか・何を待っているか・止める／動かす（ADR 0108。Evertome の上の帯にならう）
export function ProductStatus({ reload }: { reload: () => void }) {
  const { data } = useApi<Overview>("/overview");
  const product = useApi<ProductDetail>("").data;
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  if (!data || !product) return <div className="mb-6 h-[52px] rounded-lg border border-border bg-surface ac-skeleton" aria-hidden="true" />;

  const limited = data.blocked_until !== null && data.blocked_until * 1000 > Date.now();
  const tone = product.paused ? "bad" : !data.runner.alive ? "bad" : limited ? "wait" : data.running.length > 0 ? "busy" : "good";
  const DOT = { good: "bg-good", bad: "bg-bad", wait: "bg-wait", busy: "bg-busy animate-pulse" }[tone];
  const head = product.paused
    ? "自動の仕事を止めています"
    : !data.runner.alive
      ? "ランナーは止まっている"
      : limited
        ? "利用枠の上限で待っています"
        : data.running.length > 0
          ? `ランナーが動いている（枠 ${data.running.length} / ${data.max_parallel}）`
          : "ランナーは動いている（手が空いている）";
  const note = product.paused
    ? product.paused.reason
    : !data.runner.alive
      ? data.runner.heartbeat === null
        ? "まだ一度も動いていない。"
        : `最後の印 ${clock(data.runner.heartbeat)}。サーバーが起こし直す。`
      : limited
        ? `${data.blocked_reason ?? "利用枠の上限"}。${clock(data.blocked_until)} まで新しい実行を起こさない。`
        : data.running.length > 0
          ? data.running.map((r) => `${r.run_id}（${r.role}）`).join("・")
          : `最後の印 ${clock(data.runner.heartbeat)}。`;

  async function set(pause: boolean) {
    if (!product) return;
    try {
      await postJson(api(pause ? "/pause" : "/resume"), {});
      toast("good", pause ? `${product.title} の自動の仕事を止めました` : `${product.title} の自動の仕事を動かしました`);
      reload();
      refreshAll();
    } catch (err) {
      toast("bad", `変えられませんでした：${String(err)}`);
    }
  }

  return (
    <>
    <div
      data-testid="product-status"
      role="status"
      className="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-border bg-surface px-4 py-2.5"
    >
      <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${DOT}`} />
      <span className="text-[13px] font-medium">{head}</span>
      <span className="min-w-0 flex-1 truncate text-xs text-muted">{note}</span>
      <div className="ml-auto flex items-center gap-2">
        {product.paused ? (
          <Button size="sm" variant="primary" icon="play" onClick={() => void set(false)}>
            自動の仕事を動かす
          </Button>
        ) : (
          <Button size="sm" icon="pause" onClick={() => setAsking(true)}>
            自動の仕事を止める
          </Button>
        )}
      </div>
    </div>
    {asking && (
      <ConfirmDialog
        open
        title="自動の仕事を止めますか"
        confirm="止める"
        variant="danger"
        onClose={() => setAsking(false)}
        onConfirm={async () => {
          await set(true);
          setAsking(false);
        }}
      >
        {product.title} の自動の仕事を止めます。止めている間は Issue も PR も見ません。動いている途中の実行は、終わるまで待ちます。あとから「自動の仕事を動かす」で戻せます。
      </ConfirmDialog>
    )}
    </>
  );
}
