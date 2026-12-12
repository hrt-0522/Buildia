import { type Run, useList } from "../lib/api";
import { clock, RUN_STATUS, seconds, tokens, usd, VERDICT } from "../lib/format";
import { Link } from "../lib/router";
import { Badge, Loading, Title, verdictTone } from "./ui";

export function RunsPage() {
  const { data, error } = useList<Run>("/runs");
  if (!data) return <Loading error={error} />;
  return (
    <>
      <Title note="エージェントの実行 1 回が 1 行。新しいものが上。">実行の一覧</Title>
      <div className="overflow-x-auto">
      <table className="w-full table-fixed border-collapse text-sm">
        <thead>
          <tr className="border-b border-border-strong text-left text-muted">
            <th className="w-40 py-2">実行</th>
            <th className="py-2">役</th>
            <th className="w-36 py-2">結果</th>
            <th className="w-24 py-2 text-right">時間</th>
            <th className="w-28 py-2 text-right">出力トークン</th>
            <th className="w-20 py-2 text-right">額</th>
            <th className="w-24 py-2 text-right">始まり</th>
          </tr>
        </thead>
        <tbody>
          {data.map((r) => (
            <tr key={r.run_id} data-testid="run-row" className="border-b border-border">
              <td className="truncate py-2 font-mono" data-testid={`run-${r.run_id}`}>
                <Link href={`/runs/${r.run_id}`} className="underline">
                  {r.run_id}
                </Link>
              </td>
              <td className="truncate py-2">{r.role}</td>
              <td className="py-2" data-testid={`verdict-${r.run_id}`}>
                {r.status === "finished" ? (
                  <Badge tone={verdictTone(r.verdict)}>{VERDICT[r.verdict ?? ""] ?? r.verdict}</Badge>
                ) : (
                  <Badge tone={r.status === "running" ? "busy" : "plain"}>{RUN_STATUS[r.status] ?? r.status}</Badge>
                )}
              </td>
              <td className="py-2 text-right">{seconds(r.duration_s)}</td>
              <td className="py-2 text-right">{tokens(r.output_tokens)}</td>
              <td className="py-2 text-right">{usd(r.cost_usd)}</td>
              <td className="py-2 text-right">{clock(r.started_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
</div>
    </>
  );
}
