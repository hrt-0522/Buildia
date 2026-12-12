import { useEffect, useState } from "react";
import {
  type ConfigChange,
  type ConfigProposal,
  getAll,
  getJson,
  postJson,
  type ProductionConfig,
  type ScoreSet,
} from "../lib/api";
import { rootApi } from "../lib/base";
import { Badge, Loading, Section, Title } from "./ui";

// 設定の直しの案（M17）：評価の実験から、プログラムが機械の採点だけで出した案。本番の設定を変えるのは、人の採用だけ

const STATUS: Record<ConfigProposal["status"], { label: string; tone: "good" | "bad" | "wait" | "plain" }> = {
  proposed: { label: "決めていない", tone: "wait" },
  adopted: { label: "採用した", tone: "good" },
  rejected: { label: "見送った", tone: "plain" },
  superseded: { label: "古くなった", tone: "plain" },
  rolled_back: { label: "巻き戻した", tone: "bad" },
};

const SCORES: { key: keyof ScoreSet; label: string; kind: "rate" | "count" | "usd" | "s"; better: "higher" | "lower" }[] = [
  { key: "hidden_tests", label: "受け入れテスト", kind: "rate", better: "higher" },
  { key: "merged", label: "マージまで", kind: "rate", better: "higher" },
  { key: "attempts", label: "試行", kind: "count", better: "lower" },
  { key: "stopped_for_human", label: "人の確認待ち", kind: "rate", better: "lower" },
  { key: "gate_leak", label: "関門の甘さ", kind: "rate", better: "lower" },
  { key: "cost_usd", label: "額", kind: "usd", better: "lower" },
  { key: "duration_s", label: "時間", kind: "s", better: "lower" },
];

function value(x: number, kind: string): string {
  if (kind === "rate") return `${(x * 100).toFixed(0)}%`;
  if (kind === "usd") return `$${x.toFixed(2)}`;
  if (kind === "s") return `${Math.round(x)} 秒`;
  return x.toFixed(1);
}

function delta(x: number, kind: string, better: "higher" | "lower") {
  if (Math.abs(x) < 1e-9) return <span className="text-muted">±0</span>;
  const good = better === "higher" ? x > 0 : x < 0;
  const text = `${x > 0 ? "+" : "−"}${value(Math.abs(x), kind)}`;
  return <span className={good ? "text-good" : "text-bad"}>{text}</span>;
}

function when(t: number | null): string {
  return t === null ? "—" : new Date(t * 1000).toLocaleString("ja-JP");
}

function Diff({ diff }: { diff: ConfigChange }) {
  const rows: string[] = [];
  for (const [k, v] of Object.entries(diff.models)) rows.push(`モデル（${k}）：${v}`);
  if (diff.limits.max_attempts !== null) rows.push(`試行の上限：${diff.limits.max_attempts}`);
  if (diff.limits.max_rounds !== null) rows.push(`周の上限：${diff.limits.max_rounds}`);
  for (const [role, text] of Object.entries(diff.prompt_additions)) rows.push(`${role}の指示に足す：${text}`);
  if (rows.length === 0) return <p className="text-sm text-muted">差分なし（コードの設定のまま）</p>;
  return (
    <ul className="list-disc pl-5 text-sm" data-testid="diff">
      {rows.map((r) => (
        <li key={r} className="break-all">
          {r}
        </li>
      ))}
    </ul>
  );
}

function Evidence({ p }: { p: ConfigProposal }) {
  return (
    <div className="overflow-x-auto">
      <div className="overflow-x-auto">
      <table className="w-full text-left text-sm" data-testid={`evidence-${p.id}`}>
        <thead className="text-xs text-muted">
          <tr>
            <th className="py-1 pr-3">問題</th>
            {SCORES.map((s) => (
              <th key={s.key} className="pr-3">
                {s.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {p.evidence.problems.map((row) => (
            <tr key={row.problem} className="border-t border-border" data-testid={`problem-${row.problem}`}>
              <td className="py-1.5 pr-3 font-mono">
                {row.problem}
                <span className="ml-1 text-xs text-muted">×{row.runs}</span>
              </td>
              {SCORES.map((s) => (
                <td key={s.key} className="pr-3" title={`${value(row.baseline[s.key], s.kind)} → ${value(row.candidate[s.key], s.kind)}`}>
                  {delta(row.delta[s.key], s.kind, s.better)}
                </td>
              ))}
            </tr>
          ))}
          <tr className="border-t-2 border-border-strong font-bold">
            <td className="py-1.5 pr-3">平均</td>
            {SCORES.map((s) => (
              <td key={s.key} className="pr-3">
                {delta(p.evidence.delta[s.key], s.kind, s.better)}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
</div>
    </div>
  );
}

type Asking = { id: string; action: "adopt" | "reject" } | null;

function Card({ p, asking, ask, done }: { p: ConfigProposal; asking: Asking; ask: (a: Asking) => void; done: () => void }) {
  const [note, setNote] = useState("");
  const [fakeOk, setFakeOk] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const status = STATUS[p.status];
  const open = asking?.id === p.id ? asking.action : null;

  async function decide(action: "adopt" | "reject") {
    setError(null);
    try {
      const body = action === "adopt" ? { note: note || null, accept_fake_evidence: fakeOk } : { note: note || null };
      await postJson(rootApi(`/proposals/${encodeURIComponent(p.id)}/${action}`), body);
      ask(null);
      done();
    } catch (e) {
      setError(String(e));
    }
  }

  return (
    <article className="mb-6 rounded-lg border border-border bg-surface p-4" data-testid={`proposal-${p.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-bold">{p.candidate}</h3>
        <Badge tone={status.tone}>{status.label}</Badge>
        {p.fake && <Badge tone="bad">作り物の役の実験</Badge>}
        {p.stale && <Badge tone="bad">基準が今の本番と違う</Badge>}
      </div>
      <p className="mt-1 text-sm text-muted">{p.candidate_description}</p>
      <p className="mt-1 text-xs text-muted">
        実験 <span className="font-mono">{p.experiment_id}</span>・問題のセット {p.suite}・基準 {p.baseline}（
        <span className="font-mono">{p.baseline_version}</span>）→ 採用後 <span className="font-mono">{p.candidate_version}</span>・決まり{" "}
        {p.policy_version}
      </p>
      <p className="mt-2 text-sm">良くなった点：{p.evidence.improved.join("・")}</p>
      <div className="mt-2">
        <Diff diff={p.diff} />
      </div>
      <div className="mt-3">
        <Evidence p={p} />
      </div>
      {p.status !== "proposed" && (
        <p className="mt-2 text-xs text-muted">
          {when(p.decided_at)}・{p.decided_by ?? "—"}
          {p.note ? `・${p.note}` : ""}
        </p>
      )}
      {p.status === "proposed" && !p.stale && open === null && (
        <div className="mt-3 flex gap-2">
          <button type="button" className="rounded bg-accent px-3 py-1.5 text-sm text-accent-fg" onClick={() => ask({ id: p.id, action: "adopt" })}>
            採用する
          </button>
          <button type="button" className="rounded-lg border border-border-strong px-3 py-1.5 text-sm" onClick={() => ask({ id: p.id, action: "reject" })}>
            見送る
          </button>
        </div>
      )}
      {p.status === "proposed" && p.stale && (
        <p className="mt-3 text-sm text-bad">今の本番の設定を基準にして、実験をやり直してください。</p>
      )}
      {open !== null && (
        <div className="mt-3 rounded bg-surface-2 p-3" role="dialog" aria-label="確かめ" data-testid="confirm">
          <p className="text-sm font-bold">
            {open === "adopt"
              ? "本番の設定を、この案の差分にします。ランナーが次に起きたときから効きます。"
              : "この案を見送ります。本番の設定は変わりません。"}
          </p>
          {open === "adopt" && p.fake && (
            <label className="mt-2 flex items-center gap-2 text-sm">
              <input type="checkbox" checked={fakeOk} onChange={(e) => setFakeOk(e.target.checked)} />
              作り物の役の実験から出た案で、本物の役の良し悪しは分からないと分かっている
            </label>
          )}
          <label className="mt-2 block text-sm">
            メモ（任意）
            <input className="mt-1 block w-full rounded-lg border border-border-strong px-2 py-1" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              className="rounded bg-accent px-3 py-1.5 text-sm text-accent-fg disabled:opacity-40"
              disabled={open === "adopt" && p.fake && !fakeOk}
              onClick={() => decide(open)}
            >
              {open === "adopt" ? "採用を決める" : "見送りを決める"}
            </button>
            <button type="button" className="rounded-lg border border-border-strong px-3 py-1.5 text-sm" onClick={() => ask(null)}>
              やめる
            </button>
          </div>
          {error && <p className="mt-2 text-sm text-bad">{error}</p>}
        </div>
      )}
    </article>
  );
}

export function ProposalsPage() {
  const [tick, setTick] = useState(0);
  const [asking, setAsking] = useState<Asking>(null);
  const [rollingBack, setRollingBack] = useState(false);
  const [state, setState] = useState<{ items: ConfigProposal[]; config: ProductionConfig } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    Promise.all([getAll<ConfigProposal>(rootApi("/proposals")), getJson<ProductionConfig>(rootApi("/config"))])
      .then(([items, config]) => alive && setState({ items, config }))
      .catch((e: unknown) => alive && setError(String(e)));
    return () => {
      alive = false;
    };
  }, [tick]);
  const reload = () => setTick((t) => t + 1);
  if (!state) return <Loading error={error} />;

  async function rollback() {
    try {
      await postJson(rootApi("/config/rollback"), {});
      setRollingBack(false);
      reload();
    } catch (e) {
      setError(String(e));
    }
  }

  const c = state.config;
  return (
    <>
      <Title note="評価の実験の結果から、プログラムが機械の採点（受け入れテスト・マージ・試行・人の確認待ち）だけで出した案。LLM の点は使いません。本番の設定が変わるのは、ここで人が採用したときだけです。案は、どのアプリにも同じように効きます。">
        設定の直しの案
      </Title>
      <Section title="今の本番の設定">
        <div className="rounded-lg border border-border bg-surface p-4" data-testid="production">
          <p className="text-sm">
            {c.name ? `${c.name}（案 ${c.proposal_id ?? "—"}、${when(c.adopted_at)}）` : "コードの設定のまま"}・設定のバージョン{" "}
            <span className="font-mono">{c.version}</span>
          </p>
          <div className="mt-2">
            <Diff diff={c.diff} />
          </div>
          {c.can_roll_back && !rollingBack && (
            <button type="button" className="mt-3 rounded-lg border border-border-strong px-3 py-1.5 text-sm" onClick={() => setRollingBack(true)}>
              1 つ前に戻す
            </button>
          )}
          {rollingBack && (
            <div className="mt-3 rounded bg-surface-2 p-3" role="dialog" aria-label="巻き戻しの確かめ">
              <p className="text-sm font-bold">本番の設定を 1 つ前に戻します。ランナーが次に起きたときから効きます。</p>
              <div className="mt-2 flex gap-2">
                <button type="button" className="rounded bg-accent px-3 py-1.5 text-sm text-accent-fg" onClick={rollback}>
                  戻すと決める
                </button>
                <button type="button" className="rounded-lg border border-border-strong px-3 py-1.5 text-sm" onClick={() => setRollingBack(false)}>
                  やめる
                </button>
              </div>
            </div>
          )}
          {error && <p className="mt-2 text-sm text-bad">{error}</p>}
        </div>
      </Section>
      <Section title="案">
        {state.items.length === 0 ? (
          <p className="text-sm text-muted">まだ案はありません。評価の実験を回すと、基準より良い設定が案として出ます。</p>
        ) : (
          state.items.map((p) => <Card key={p.id} p={p} asking={asking} ask={setAsking} done={reload} />)
        )}
      </Section>
    </>
  );
}
