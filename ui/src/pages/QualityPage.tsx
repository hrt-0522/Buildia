import { type Quality, type SloObjective, useApi } from "../lib/api";
import {
  clock,
  duration,
  FAILURE_KIND,
  megabytes,
  seconds,
  tokens,
  usd,
} from "../lib/format";
import { Badge, Loading, Section, Title } from "./ui";

// 品質と費用（良くなっているか）：Collector のファイルを DuckDB で読んだもの（#114）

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

const CI_RESULT: Record<string, string> = {
  success: "合格",
  failure: "不合格",
  missing: "始まらなかった",
};

const ISSUE_KIND: Record<string, string> = {
  fix: "直し",
  feature: "機能の追加",
};

const DISK: Record<string, string> = {
  host: "Mac",
  vm: "Docker の VM（Colima）",
};

function Empty() {
  return <p className="text-sm text-muted">まだ記録がありません。</p>;
}

function pct(x: number | null): string {
  return x === null ? "—" : `${(x * 100).toFixed(1)}%`;
}

function sloTone(s: SloObjective): "good" | "bad" | "wait" | "plain" {
  if (s.alerts.length > 0) return "bad";
  if (s.met === null) return "plain";
  return s.met ? "good" : "wait";
}

export function QualityPage() {
  const { data, error } = useApi<Quality>("/quality");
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
          <p className="text-sm text-muted">
            まだ計算していません（常駐の fleet が動くと出ます）。
          </p>
        ) : (
          <div className="overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="slo-table">
            <thead className="text-xs text-muted">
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
                  className="border-t border-border"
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
</div>
        )}
      </Section>
      <Section title="関門の判定">
        {gates.length === 0 ? (
          <p className="text-sm text-muted">まだ記録がありません。</p>
        ) : (
          <div className="overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="gate-table">
            <thead className="text-xs text-muted">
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
                  className="border-t border-border"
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
</div>
        )}
        <p className="mt-2 text-sm text-muted" data-testid="attempts">
          マージしたタスク {data.attempts.merged}{" "}
          件。マージまでの試行の数の平均：
          {data.attempts.mean === null ? "—" : data.attempts.mean.toFixed(2)}（1
          なら 1 周目で合格）
        </p>
      </Section>
      <Section title="CI と人の確認待ち">
        <h3 className="text-sm font-medium">CI を待った時間</h3>
        {data.ci.length === 0 ? (
          <Empty />
        ) : (
          <ul className="text-sm">
            {data.ci.map((c) => (
              <li key={c.result} data-testid={`ci-${c.result}`}>
                {CI_RESULT[c.result] ?? c.result}：{c.count} 回・平均{" "}
                {seconds(c.count ? c.seconds / c.count : null)}（合計{" "}
                {duration(c.seconds)}）
              </li>
            ))}
          </ul>
        )}
        <h3 className="mt-3 text-sm font-medium">人の確認待ちで止まった数</h3>
        {data.human_stops.length === 0 ? (
          <p className="text-sm text-muted">止まったタスクはありません。</p>
        ) : (
          <ul className="text-sm">
            {data.human_stops.map((h) => (
              <li key={h.kind} data-testid={`human-${h.kind}`}>
                {FAILURE_KIND[h.kind] ?? h.kind}：{h.count} 回
              </li>
            ))}
          </ul>
        )}
        <h3 className="mt-3 text-sm font-medium">
          入口の Issue からマージまでの時間
        </h3>
        {data.lead_times.length === 0 ? (
          <Empty />
        ) : (
          <ul className="text-sm">
            {data.lead_times.map((l) => (
              <li key={l.kind} data-testid={`lead-${l.kind}`}>
                {ISSUE_KIND[l.kind] ?? l.kind}：{l.count} 件・平均{" "}
                {duration(l.mean_s)}
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="メモリとディスク">
        <h3 className="text-sm font-medium">
          役のコンテナのメモリの最大（1 回の実行の中で）
        </h3>
        {data.memory.length === 0 ? (
          <Empty />
        ) : (
          <ul className="text-sm">
            {data.memory.map((m) => (
              <li key={m.role} data-testid={`memory-${m.role}`}>
                {m.role}：{megabytes(m.max_mb)}（{m.count} 回の実行で）
              </li>
            ))}
          </ul>
        )}
        <h3 className="mt-3 text-sm font-medium">
          ディスクの空き（最後に測ったもの）
        </h3>
        {data.disk.length === 0 ? (
          <Empty />
        ) : (
          <ul className="text-sm">
            {data.disk.map((d) => (
              <li key={d.location} data-testid={`disk-${d.location}`}>
                {DISK[d.location] ?? d.location}：{megabytes(d.free_mb)}（
                {clock(d.at)}）
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="待ち">
        {data.waits.length === 0 ? (
          <p className="text-sm text-muted">待ちはありません。</p>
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
