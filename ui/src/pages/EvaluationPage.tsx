import { useApi } from "../lib/api";
import { Loading, Section, Title } from "./ui";

// 評価の枠（どの設定が良いか）：設定のバージョンごとに並べる。外からの採点は M15（#117）で入る

type Config = {
  config_version: string;
  gates: { pass: number; fail: number; human: number };
  pass_rate: number | null;
  merged: number;
  attempts_mean: number | null;
  external: number | null;
};

function pct(x: number | null): string {
  return x === null ? "—" : `${(x * 100).toFixed(1)}%`;
}

export function EvaluationPage() {
  const { data, error } = useApi<{ configs: Config[] }>("/api/evaluation");
  if (!data) return <Loading error={error} />;
  return (
    <>
      <Title note="設定のバージョン（役の指示・モデル・上限・スキル・設計書の種類をまとめた指紋）ごとに、関門の判定とマージまでの試行の数を並べる。外からの採点（隠した受け入れテスト）は、評価の基盤（M15）で入る。">
        評価
      </Title>
      <Section title="設定のバージョンごと">
        {data.configs.length === 0 ? (
          <p className="text-sm text-slate-500">まだ記録がありません。</p>
        ) : (
          <table
            className="w-full text-left text-sm"
            data-testid="config-table"
          >
            <thead className="text-xs text-slate-500">
              <tr>
                <th className="py-1 pr-3">設定のバージョン</th>
                <th className="pr-3">関門の合格率</th>
                <th className="pr-3">合格・不合格・人の確認待ち</th>
                <th className="pr-3">マージまでの試行の平均</th>
                <th className="pr-3">外からの採点</th>
              </tr>
            </thead>
            <tbody>
              {data.configs.map((c) => (
                <tr
                  key={c.config_version}
                  data-testid={`config-${c.config_version}`}
                  className="border-t border-slate-200"
                >
                  <td className="py-1.5 pr-3 font-mono">{c.config_version}</td>
                  <td className="pr-3">{pct(c.pass_rate)}</td>
                  <td className="pr-3">
                    {c.gates.pass}・{c.gates.fail}・{c.gates.human}
                  </td>
                  <td className="pr-3">
                    {c.attempts_mean === null
                      ? "—"
                      : c.attempts_mean.toFixed(2)}
                  </td>
                  <td className="pr-3 text-slate-500">
                    {c.external === null ? "M15 で入る" : c.external}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>
    </>
  );
}
