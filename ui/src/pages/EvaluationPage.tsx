import { type FormEvent, useEffect, useState } from "react";
import {
  type Evaluation,
  type Experiment,
  type ExperimentRun,
  type ExternalScores,
  getAll,
  type JudgeAgreement,
  type NewRating,
  postJson,
  type Rating,
  useApi,
  useVersion,
} from "../lib/api";
import { rootApi } from "../lib/base";
import { Badge, Loading, Section, Title } from "./ui";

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

// LLM の採点役と人の採点の観点（core.evaluation.JUDGE_CRITERIA と同じ並び）
const CRITERIA = [
  { key: "requirements_fit", short: "要求", label: "要求との合い方" },
  { key: "readability", short: "読みやすさ", label: "読みやすさ" },
  { key: "design_consistency", short: "設計書", label: "設計書との食い違い" },
] as const;
type Criterion = (typeof CRITERIA)[number]["key"];

function judge(e: ExternalScores): string {
  const known = CRITERIA.filter((c) => e.judge[c.key] !== undefined);
  if (known.length === 0) return "まだ無い";
  return known.map((c) => `${c.short} ${num(e.judge[c.key], 1)}`).join("・");
}

// LLM の点は参考。人の点と合うと確かめるまでは「確かめていない」と出し、並べ替えにも使わない
function Unverified({ agreement }: { agreement: JudgeAgreement }) {
  if (agreement.status === "verified") return null;
  return <Badge tone="wait">確かめていない</Badge>;
}

function Agreement({ a }: { a: JudgeAgreement }) {
  return (
    <div className="space-y-1 text-sm" data-testid="judge-agreement">
      <p>
        {a.status === "verified" ? <Badge tone="good">人の点と合う</Badge> : <Badge tone="wait">確かめていない</Badge>}
      </p>
      <p className="text-muted">
        LLM と人の両方の点がある回：{a.rated} / {a.min_rated}（{a.pairs} 組）・差が 1 以内：{pct(a.within_one)}
        ・重み付きのカッパ：{num(a.kappa)}（{a.min_kappa} 以上で合うとみなす）
      </p>
      <p className="text-xs text-muted">
        LLM の点は参考です。関門にも、設定を選ぶ決め手にも使いません。回が {a.min_rated}{" "}
        つに足りないか、カッパが {a.min_kappa} を下回るあいだは「確かめていない」と出します。
      </p>
    </div>
  );
}

function runKey(e: Experiment, r: ExperimentRun): string {
  return `${e.experiment_id}-${r.problem}-${r.config}-${r.repeat}`;
}

const OUTCOME: Record<ExperimentRun["outcome"], string> = {
  merged: "マージした",
  waiting_human: "人の確認待ち",
  timeout: "時間切れ",
  stuck: "止まった",
};

function RateForm({ e, r, onSaved }: { e: Experiment; r: ExperimentRun; onSaved: () => void }) {
  const start = (k: Criterion) => String(r.human?.[k] ?? r.judge?.[k].score ?? 3);
  const [values, setValues] = useState<Record<Criterion, string>>({
    requirements_fit: start("requirements_fit"),
    readability: start("readability"),
    design_consistency: start("design_consistency"),
  });
  const [message, setMessage] = useState<string | null>(null);

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    const body: NewRating = {
      problem: r.problem,
      config: r.config,
      repeat: r.repeat,
      requirements_fit: Number(values.requirements_fit),
      readability: Number(values.readability),
      design_consistency: Number(values.design_consistency),
    };
    try {
      await postJson<Rating>(rootApi(`/experiments/${e.experiment_id}/ratings`), body);
      setMessage(null);
      onSaved();
    } catch (err) {
      setMessage(`残せませんでした：${String(err)}`);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
      {CRITERIA.map((c) => (
        <label key={c.key} className="text-xs text-muted">
          {c.label}{" "}
          <select
            className="rounded-lg border border-border-strong px-1 py-0.5"
            value={values[c.key]}
            onChange={(ev) => setValues((v) => ({ ...v, [c.key]: ev.target.value }))}
          >
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
      ))}
      <button type="submit" className="rounded bg-code-bg px-2 py-0.5 text-xs text-accent-fg">
        人の点を残す
      </button>
      {message && <span className="text-xs text-bad">{message}</span>}
    </form>
  );
}

function Experiments() {
  const v = useVersion();
  const [reload, setReload] = useState(0);
  const [state, setState] = useState<{ data: Experiment[] | null; error: string | null }>({ data: null, error: null });
  useEffect(() => {
    let alive = true;
    getAll<Experiment>(rootApi("/experiments"))
      .then((data) => alive && setState({ data, error: null }))
      .catch((e: unknown) => alive && setState((s) => ({ data: s.data, error: String(e) })));
    return () => {
      alive = false;
    };
  }, [v, reload]);
  if (!state.data) return <Loading error={state.error} />;
  if (state.data.length === 0) return <p className="text-sm text-muted">まだ実験がありません。</p>;
  return (
    <div className="space-y-6">
      {state.data.map((e) => (
        <div key={e.experiment_id} data-testid={`experiment-${e.experiment_id}`}>
          <h3 className="mb-1 text-sm font-bold">
            <span className="font-mono">{e.experiment_id}</span>（{e.suite}
            {e.fake ? "・作り物の役" : ""}）
          </h3>
          <div className="overflow-x-auto">
            <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1 pr-3">問題</th>
                  <th className="pr-3">設定</th>
                  <th className="pr-3">終わり方</th>
                  <th className="pr-3">受け入れテスト</th>
                  <th className="pr-3">LLM の点（参考）</th>
                  <th className="pr-3">人の点</th>
                </tr>
              </thead>
              <tbody>
                {e.runs.map((r) => (
                  <tr key={runKey(e, r)} data-testid={`run-${runKey(e, r)}`} className="border-t border-border align-top">
                    <td className="py-1.5 pr-3">{r.problem}</td>
                    <td className="pr-3">
                      {r.config}
                      {r.repeat > 1 ? `（${r.repeat} 回目）` : ""}
                    </td>
                    <td className="pr-3">{OUTCOME[r.outcome]}</td>
                    <td className="pr-3">{pct(r.hidden_tests)}</td>
                    <td className="pr-3 text-muted">
                      {r.judge === null ? (
                        "—"
                      ) : (
                        <ul>
                          {CRITERIA.map((c) => (
                            <li key={c.key} title={r.judge?.[c.key].reason}>
                              {c.short} {r.judge?.[c.key].score}
                              <span className="ml-1 text-xs text-muted">{r.judge?.[c.key].reason}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                    <td className="pr-3">
                      <p data-testid={`human-${runKey(e, r)}`}>
                        {r.human === null
                          ? "まだ"
                          : CRITERIA.map((c) => r.human?.[c.key]).join("・")}
                      </p>
                      {r.outcome === "merged" && (
                        <RateForm e={e} r={r} onSaved={() => setReload((n) => n + 1)} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
</div>
          </div>
        </div>
      ))}
    </div>
  );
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
          <p className="text-sm text-muted">まだ記録がありません。</p>
        ) : (
          <div className="overflow-x-auto">
            <div className="overflow-x-auto">
            <table
              className="w-full text-left text-sm"
              data-testid="config-table"
            >
              <thead className="text-xs text-muted">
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
                      className="border-t border-border"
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
                          className="pr-3 text-muted"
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
                          <td className="pr-3 text-muted">
                            {judge(e)}{" "}
                            {Object.keys(e.judge).length > 0 && (
                              <Unverified agreement={data.judge_agreement} />
                            )}
                          </td>
                        </>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
</div>
          </div>
        )}
      </Section>
      <Section title="LLM の点と人の点の合い方">
        <Agreement a={data.judge_agreement} />
      </Section>
      <Section title="実験の問題と、人の採点">
        <p className="mb-2 text-xs text-muted">
          マージまで行った回に、LLM の採点役と同じ観点で 1〜5 の点を付けます（5 が良い。設計書との食い違いは、食い違いが無ければ 5）。
        </p>
        <Experiments />
      </Section>
    </>
  );
}
