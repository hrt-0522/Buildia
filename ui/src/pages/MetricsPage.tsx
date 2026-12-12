import { type RoleMetrics, type TaskMetrics, useList } from "../lib/api";
import { seconds, tokens, usd } from "../lib/format";
import { Loading, Section, Title } from "./ui";

function percent(n: number, d: number) {
  return d === 0 ? "—" : `${Math.round((n / d) * 100)}%`;
}

function Bar({ value, max }: { value: number; max: number }) {
  const width = max > 0 ? Math.max(2, Math.round((value / max) * 100)) : 0;
  return (
    <div className="h-2 w-full rounded bg-surface-2" aria-hidden="true">
      <div className="h-2 rounded bg-busy" style={{ width: `${width}%` }} />
    </div>
  );
}

export function MetricsPage() {
  const roles = useList<RoleMetrics>("/metrics/roles");
  const tasks = useList<TaskMetrics>("/metrics/tasks");
  if (!roles.data || !tasks.data) return <Loading error={roles.error ?? tasks.error} />;
  const entries = roles.data.map((m): [string, RoleMetrics] => [m.role, m]).sort((a, b) => b[1].cost_usd - a[1].cost_usd);
  const maxCost = Math.max(0, ...entries.map(([, m]) => m.cost_usd));
  const maxTaskCost = Math.max(0, ...tasks.data.map((t) => t.cost_usd));
  return (
    <>
      <Title note="終わった実行だけを数える。額は API の定価に直したもの（プランの利用枠の目安）。">役ごとの数</Title>
      <Section title="役ごと">
        <div className="overflow-x-auto">
          <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-muted">
              <tr>
                <th className="py-1 pr-3">役</th>
                <th className="pr-3">実行</th>
                <th className="pr-3">1 回目で合格</th>
                <th className="pr-3">時間</th>
                <th className="pr-3">トークン（入力・出力）</th>
                <th className="pr-3">キャッシュ（作成・読み）</th>
                <th className="pr-3">メモリの最大</th>
                <th className="w-40 pr-3">額</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(([role, m]) => (
                <tr key={role} data-testid={`metric-role-${role}`} className="border-t border-border">
                  <td className="py-1.5 pr-3 font-medium">{role}</td>
                  <td className="pr-3">
                    {m.runs}（合格 {m.passed}）
                  </td>
                  <td className="pr-3">{percent(m.first_passed, m.first_runs)}</td>
                  <td className="pr-3">{seconds(m.duration_s)}</td>
                  <td className="pr-3">
                    {tokens(m.input_tokens)}・{tokens(m.output_tokens)}
                  </td>
                  <td className="pr-3">
                    {tokens(m.cache_creation_input_tokens)}・{tokens(m.cache_read_input_tokens)}
                  </td>
                  <td className="pr-3">{m.max_memory_peak_mb == null ? "—" : `${Math.round(m.max_memory_peak_mb)} MB`}</td>
                  <td className="pr-3">
                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0">{usd(m.cost_usd)}</span>
                      <Bar value={m.cost_usd} max={maxCost} />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
</div>
        </div>
      </Section>
      <Section title="タスクごと">
        <div className="overflow-x-auto">
          <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-muted">
              <tr>
                <th className="py-1 pr-3">タスク</th>
                <th className="pr-3">実行</th>
                <th className="pr-3">いちばん多い試行</th>
                <th className="pr-3">時間</th>
                <th className="pr-3">トークン</th>
                <th className="w-40 pr-3">額</th>
              </tr>
            </thead>
            <tbody>
              {tasks.data.map((t) => (
                <tr key={t.task_id} data-testid="metric-task" className="border-t border-border">
                  <td className="py-1.5 pr-3 font-medium">{t.task_id}</td>
                  <td className="pr-3">{t.runs}</td>
                  <td className="pr-3">{t.max_attempt}</td>
                  <td className="pr-3">{seconds(t.duration_s)}</td>
                  <td className="pr-3">{tokens(t.tokens)}</td>
                  <td className="pr-3">
                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0">{usd(t.cost_usd)}</span>
                      <Bar value={t.cost_usd} max={maxTaskCost} />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
</div>
        </div>
      </Section>
    </>
  );
}
