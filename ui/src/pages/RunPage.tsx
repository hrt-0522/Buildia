import { Card, Stat } from "../components/Card";
import { Tabs } from "../components/Tabs";
import { type RunDetail, useApi } from "../lib/api";
import { clock, RUN_STATUS, seconds, tokens, usd, VERDICT } from "../lib/format";
import { Link } from "../lib/router";
import { Badge, LINK, Loading, Title, verdictTone } from "./ui";

// 実行 1 つの詳細：見出し（名前と結果）・要約の欄（タブを替えても残る）・タブ（ADR 0108。Evertome の実行の詳細にならう）

// 役が残した記録（record.json）のうち、画面で見せるもの
type RunRecord = { verdict: string; summary: string; changed_files: string[]; out_of_scope: string[] };

function Message({ m }: { m: Record<string, unknown> }) {
  const { type, ...rest } = m;
  return (
    <li className="border-b border-border px-4 py-2 last:border-b-0">
      <div className="text-xs font-semibold text-muted">{String(type)}</div>
      <pre className="mt-1 whitespace-pre-wrap break-all font-mono text-xs">{JSON.stringify(rest, null, 2)}</pre>
    </li>
  );
}

export function RunPage({ runId }: { runId: string }) {
  const { data, error } = useApi<RunDetail>(`/runs/${encodeURIComponent(runId)}`);
  if (!data) return <Loading error={error} />;
  const { run } = data;
  const record = data.record as RunRecord | null;
  const result =
    run.status === "finished" ? (
      <Badge tone={verdictTone(run.verdict)}>{VERDICT[run.verdict ?? ""] ?? run.verdict}</Badge>
    ) : (
      <Badge tone={run.status === "running" ? "busy" : "plain"}>{RUN_STATUS[run.status] ?? run.status}</Badge>
    );
  return (
    <>
      <Title
        note={
          <>
            {run.role}・タスク <span className="font-mono">{run.task_id}</span>・ノード {run.node_name}・{run.attempt} 回目・
            {clock(run.started_at)} 〜 {clock(run.ended_at)}
          </>
        }
      >
        <span className="font-mono">{run.run_id}</span>
      </Title>
      <div data-testid="run-summary" className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="結果" value={<span className="text-base">{result}</span>} />
        <Stat label="時間" value={seconds(run.duration_s)} />
        <Stat label="出力トークン" value={tokens(run.output_tokens)} note={`入力 ${tokens(run.input_tokens)}`} />
        <Stat label="額" value={usd(run.cost_usd)} note={`キャッシュ読み ${tokens(run.cache_read_input_tokens)}`} />
        <Stat label="メモリの最大" value={run.memory_peak_mb == null ? "—" : `${run.memory_peak_mb.toFixed(0)} MB`} />
      </div>
      <Tabs
        label="実行の中身"
        tabs={[
          {
            key: "summary",
            label: "まとめ",
            body: (
              <Card>
                {record ? (
                  <dl className="grid grid-cols-[8rem_1fr] gap-y-2 text-[13px]">
                    <dt className="text-muted">まとめ</dt>
                    <dd className="whitespace-pre-wrap">{record.summary || "—"}</dd>
                    <dt className="text-muted">変えたファイル</dt>
                    <dd className="break-all font-mono text-xs">{record.changed_files.join("、") || "なし"}</dd>
                    {record.out_of_scope.length > 0 && (
                      <>
                        <dt className="text-muted">範囲の外</dt>
                        <dd className="break-all font-mono text-xs text-bad">{record.out_of_scope.join("、")}</dd>
                      </>
                    )}
                    <dt className="text-muted">トークン</dt>
                    <dd>
                      入力 {tokens(run.input_tokens)}・出力 {tokens(run.output_tokens)}・キャッシュ作成 {tokens(run.cache_creation_input_tokens)}・キャッシュ読み{" "}
                      {tokens(run.cache_read_input_tokens)}
                    </dd>
                  </dl>
                ) : (
                  <p className="text-[13px] text-muted">役の記録はまだありません。終わると、まとめと変えたファイルが出ます。</p>
                )}
                <p className="mt-4 text-xs">
                  <Link href={`/traces`} className={LINK}>
                    トレースで時間の使い方を見る
                  </Link>
                </p>
              </Card>
            ),
          },
          {
            key: "messages",
            label: "エージェントのやり取り",
            body: (
              <Card padded={false}>
                {data.messages.length === 0 ? (
                  <p className="p-4 text-[13px] text-muted">やり取りはまだありません。</p>
                ) : (
                  <ol data-testid="messages">
                    {data.messages.map((m, i) => (
                      <Message key={i} m={m} />
                    ))}
                  </ol>
                )}
              </Card>
            ),
          },
          {
            key: "log",
            label: "コンテナのログ",
            body: (
              <pre
                data-testid="container-log"
                className="max-h-[70vh] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-code-bg p-4 font-mono text-xs text-code-fg"
              >
                {data.container_log || "（なし）"}
              </pre>
            ),
          },
        ]}
      />
    </>
  );
}
