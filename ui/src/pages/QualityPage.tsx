import { useApi } from "../lib/api";
import { seconds, tokens, usd } from "../lib/format";
import { Badge, Loading, Section, Title } from "./ui";

// 品質と費用（良くなっているか）：Collector のファイルを DuckDB で読んだもの（#114）

type Slo = {
  key: string;
  title: string;
  target: number;
  good: number;
  total: number;
  ratio: number | null;
  met: boolean | null;
  budget_left: number | null;
  alerts: { window_s: number; consumed: number | null; threshold: number }[];
};

type Quality = {
  slo: { at: number; objectives: Slo[] } | null;
  gates: { gate: string; label: string; count: number }[];
  attempts: { merged: number; mean: number | null };
  waits: { kind: string; count: number; seconds: number }[];
  tokens: { type: string; model: string; count: number }[];
  cost_usd: number;
};

const GATE: Record<string, string> = {
  run: "ノードの実行",
  validate: "設計物の形",
  ci: "CI",
  merge: "マージ",
};

const LABEL: Record<string, string> = {
  pass: "合格",
  fail: "不合格",
  human: "人の確認待ち",
};

const WAIT: Record<string, string> = {
  rate_limit: "利用枠の上限",
  memory: "メモリ",
  disk: "ディスク",
};

function pct(x: number | null): string {
  return x === null ? "—" : `${(x * 100).toFixed(1)}%`;
}

function sloTone(s: Slo): "good" | "bad" | "wait" | "plain" {
  if (s.alerts.length > 0) return "bad";
  if (s.met === null) return "plain";
  return s.met ? "good" : "wait";
}

export function QualityPage() {
  const { data, error } = useApi<Quality>("/api/quality");
  if (!data) return <Loading error={error} />;
  const gates = Object.entries(
    data.gates.reduce<Record<string, Record<string, number>>>((acc, g) => {
      acc[g.gate] = { ...(acc[g.gate] ?? {}), [g.label]: g.count };
      return acc;
    }, {}),
  );
  return (
    <>
      <Title note="観測の記録（Collector のファイル）から数えたもの。SLO は Application Creator 全体の値で、fleet が 5 分ごとに計算する。">
        品質と費用
      </Title>
      <Section title="監視の目標（SLO、28 日）">
        {data.slo === null ? (
          <p className="text-sm text-slate-500">
            まだ計算していません（常駐の fleet が動くと出ます）。
          </p>
        ) : (
          <table className="w-full text-left text-sm" data-testid="slo-table">
            <thead className="text-xs text-slate-500">
              <tr>
                <th className="py-1 pr-3">目標</th>
                <th className="pr-3">今</th>
                <th className="pr-3">目標の値</th>
                <th className="pr-3">残りの予算</th>
                <th className="pr-3">知らせ</th>
              </tr>
            </thead>
            <tbody>
              {data.slo.objectives.map((s) => (
                <tr
                  key={s.key}
                  data-testid={`slo-${s.key}`}
                  className="border-t border-slate-200"
                >
                  <td className="py-1.5 pr-3">{s.title}</td>
                  <td className="pr-3">
                    <Badge tone={sloTone(s)}>
                      {s.total === 0
                        ? "数えるものがまだない"
                        : `${pct(s.ratio)}（${s.good}/${s.total}）`}
                    </Badge>
                  </td>
                  <td className="pr-3">{pct(s.target)}</td>
                  <td className="pr-3">{pct(s.budget_left)}</td>
                  <td className="pr-3">
                    {s.alerts.length === 0
                      ? "—"
                      : s.alerts
                          .map(
                            (a) =>
                              `${a.window_s / 3600} 時間で予算の ${a.consumed === null ? "全部" : pct(a.consumed)}`,
                          )
                          .join("・")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>
      <Section title="関門の判定">
        {gates.length === 0 ? (
          <p className="text-sm text-slate-500">まだ記録がありません。</p>
        ) : (
          <table className="w-full text-left text-sm" data-testid="gate-table">
            <thead className="text-xs text-slate-500">
              <tr>
                <th className="py-1 pr-3">関門</th>
                {Object.values(LABEL).map((l) => (
                  <th key={l} className="pr-3">
                    {l}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {gates.map(([gate, counts]) => (
                <tr
                  key={gate}
                  data-testid={`gate-${gate}`}
                  className="border-t border-slate-200"
                >
                  <td className="py-1.5 pr-3">{GATE[gate] ?? gate}</td>
                  {Object.keys(LABEL).map((l) => (
                    <td key={l} className="pr-3">
                      {counts[l] ?? 0}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="mt-2 text-sm text-slate-600" data-testid="attempts">
          マージしたタスク {data.attempts.merged}{" "}
          件。マージまでの試行の数の平均：
          {data.attempts.mean === null ? "—" : data.attempts.mean.toFixed(2)}（1
          なら 1 周目で合格）
        </p>
      </Section>
      <Section title="待ち">
        {data.waits.length === 0 ? (
          <p className="text-sm text-slate-500">待ちはありません。</p>
        ) : (
          <ul className="text-sm">
            {data.waits.map((w) => (
              <li key={w.kind}>
                {WAIT[w.kind] ?? w.kind}：{w.count} 回・{seconds(w.seconds)}
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="費用（役のコンテナの Claude Code）">
        <p className="text-sm" data-testid="cost">
          額（API の定価に直したもの）：{usd(data.cost_usd)}
        </p>
        {data.tokens.length > 0 && (
          <ul className="mt-2 text-sm">
            {data.tokens.map((x) => (
              <li key={`${x.type}-${x.model}`}>
                {x.model}・{x.type}：{tokens(x.count)}
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}
