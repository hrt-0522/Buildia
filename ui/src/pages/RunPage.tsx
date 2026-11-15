import { type Run, useApi } from "../lib/api";
import { clock, RUN_STATUS, seconds, tokens, usd, VERDICT } from "../lib/format";
import { Link } from "../lib/router";
import { Badge, Loading, Section, Title, verdictTone } from "./ui";

type Detail = {
  run: Run;
  record: { verdict: string; summary: string; changed_files: string[]; out_of_scope: string[] } | null;
  messages: Record<string, unknown>[];
  container_log: string;
};

function Message({ m }: { m: Record<string, unknown> }) {
  const { type, ...rest } = m;
  return (
    <li className="border-b border-slate-200 py-2">
      <div className="text-xs font-bold text-slate-600">{String(type)}</div>
      <pre className="mt-1 whitespace-pre-wrap break-all font-mono text-xs">{JSON.stringify(rest, null, 2)}</pre>
    </li>
  );
}

export function RunPage({ runId }: { runId: string }) {
  const { data, error } = useApi<Detail>(`/api/runs/${encodeURIComponent(runId)}`);
  if (!data) return <Loading error={error} />;
  const { run, record } = data;
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/runs" className="underline">
          実行の一覧
        </Link>
      </p>
      <Title note={`${run.role}・タスク ${run.task_id}・ノード ${run.node_name}・${run.attempt} 回目`}>{run.run_id}</Title>
      <dl className="mb-8 grid grid-cols-[8rem_1fr] gap-y-2 text-sm">
        <dt className="text-slate-600">結果</dt>
        <dd>
          {run.status === "finished" ? (
            <Badge tone={verdictTone(run.verdict)}>{VERDICT[run.verdict ?? ""] ?? run.verdict}</Badge>
          ) : (
            <Badge tone="plain">{RUN_STATUS[run.status] ?? run.status}</Badge>
          )}
        </dd>
        <dt className="text-slate-600">時間</dt>
        <dd>
          {clock(run.started_at)} 〜 {clock(run.ended_at)}（{seconds(run.duration_s)}）
        </dd>
        <dt className="text-slate-600">トークン</dt>
        <dd>
          入力 {tokens(run.input_tokens)}・出力 {tokens(run.output_tokens)}・キャッシュ作成 {tokens(run.cache_creation_input_tokens)}・キャッシュ読み{" "}
          {tokens(run.cache_read_input_tokens)}・{usd(run.cost_usd)}
        </dd>
        <dt className="text-slate-600">メモリの最大</dt>
        <dd>{run.memory_peak_mb == null ? "—" : `${run.memory_peak_mb.toFixed(0)} MB`}</dd>
        {record && (
          <>
            <dt className="text-slate-600">変えたファイル</dt>
            <dd className="break-all font-mono">{record.changed_files.join("、") || "なし"}</dd>
            {record.out_of_scope.length > 0 && (
              <>
                <dt className="text-slate-600">範囲の外</dt>
                <dd className="break-all font-mono text-rose-700">{record.out_of_scope.join("、")}</dd>
              </>
            )}
            <dt className="text-slate-600">まとめ</dt>
            <dd className="whitespace-pre-wrap">{record.summary || "—"}</dd>
          </>
        )}
      </dl>
      <Section title="エージェントのやり取り">
        <ol data-testid="messages">
          {data.messages.map((m, i) => (
            <Message key={i} m={m} />
          ))}
        </ol>
      </Section>
      <Section title="コンテナのログ">
        <pre className="whitespace-pre-wrap break-all rounded bg-slate-900 p-4 font-mono text-xs text-slate-100">
          {data.container_log || "（なし）"}
        </pre>
      </Section>
    </>
  );
}
