import { type Evaluation, type ExternalScores, useApi } from "../lib/api";
import { Loading, Section, Title } from "./ui";

// 評価の枠（どの設定が良いか）：設定のバージョンごとに、関門の判定（このアプリ）と外からの採点（評価の実験）を並べる

function pct(x: number | null | undefined): string {
  return x === null || x === undefined ? "—" : `${(x * 100).toFixed(1)}%`;
}

function num(x: number | null | undefined, digits = 2): string {
  return x === null || x === undefined ? "—" : x.toFixed(digits);
}

function usd(x: number | null | undefined): string {
  return x === null || x === undefined ? "—" : `$${x.toFixed(2)}`;
}

function seconds(x: number | null | undefined): string {
  return x === null || x === undefined ? "—" : `${Math.round(x)} 秒`;
}

function judge(e: ExternalScores): string {
  const entries = Object.entries(e.judge);
  if (entries.length === 0) return "まだ無い";
  return entries.map(([k, v]) => `${k} ${num(v, 1)}`).join("・");
}

const EXTERNAL_COLUMNS = [
  "受け入れテスト",
  "マージまで",
  "試行",
  "人の確認待ち",
  "関門の甘さ",
  "額",
  "時間",
  "LLM の点（参考）",
];

export function EvaluationPage() {
  const { data, error } = useApi<Evaluation>("/evaluation");
  if (!data) return <Loading error={error} />;
  return (
    <>
      <Title note="設定のバージョン（役の指示・モデル・上限・スキル・設計書の種類をまとめた指紋）ごとに、このアプリの関門の判定と、評価の実験の外からの採点（役に見せない受け入れテストなど）を並べる。外からの採点は、問題のセットを解かせた回の平均。">
        評価
      </Title>
      <Section title="設定のバージョンごと">
        {data.configs.length === 0 ? (
          <p className="text-sm text-slate-500">まだ記録がありません。</p>
        ) : (
          <div className="overflow-x-auto">
            <table
              className="w-full text-left text-sm"
              data-testid="config-table"
            >
              <thead className="text-xs text-slate-500">
                <tr>
                  <th className="py-1 pr-3" rowSpan={2}>
                    設定のバージョン
                  </th>
                  <th className="pr-3" colSpan={3}>
                    関門（このアプリ）
                  </th>
                  <th className="pr-3" colSpan={EXTERNAL_COLUMNS.length}>
                    外からの採点（評価の実験）
                  </th>
                </tr>
                <tr>
                  <th className="pr-3">合格率</th>
                  <th className="pr-3">合格・不合格・人</th>
                  <th className="pr-3">試行の平均</th>
                  {EXTERNAL_COLUMNS.map((c) => (
                    <th key={c} className="pr-3">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.configs.map((c) => {
                  const e = c.experiment;
                  return (
                    <tr
                      key={c.config_version}
                      data-testid={`config-${c.config_version}`}
                      className="border-t border-slate-200"
                    >
                      <td className="py-1.5 pr-3 font-mono">
                        {c.config_version}
                      </td>
                      <td className="pr-3">{pct(c.pass_rate)}</td>
                      <td className="pr-3">
                        {c.gates.pass}・{c.gates.fail}・{c.gates.human}
                      </td>
                      <td className="pr-3">{num(c.attempts_mean)}</td>
                      {e === null ? (
                        <td
                          className="pr-3 text-slate-500"
                          colSpan={EXTERNAL_COLUMNS.length}
                        >
                          実験なし
                        </td>
                      ) : (
                        <>
                          <td className="pr-3" title={`${e.runs} 回の平均`}>
                            {pct(e.hidden_tests)}
                          </td>
                          <td className="pr-3">{pct(e.merged_rate)}</td>
                          <td className="pr-3">{num(e.attempts_mean)}</td>
                          <td className="pr-3">
                            {pct(e.stopped_for_human_rate)}
                          </td>
                          <td className="pr-3">{pct(e.gate_leak_rate)}</td>
                          <td className="pr-3">{usd(e.cost_usd_mean)}</td>
                          <td className="pr-3">{seconds(e.duration_s_mean)}</td>
                          <td className="pr-3 text-slate-500">{judge(e)}</td>
                        </>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </>
  );
}
