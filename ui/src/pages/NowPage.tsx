import { type Overview, useApi } from "../lib/api";
import { clock, TASK_STATUS } from "../lib/format";
import { Link } from "../lib/router";
import { Badge, Loading, Section, Title } from "./ui";

function statusOf(t: Overview["tasks"][number]) {
  if (t.blocked) return <Badge tone="plain">止まっている（依存先が人の確認待ち）</Badge>;
  const tone = t.status === "done" ? "good" : t.status === "waiting_human" ? "bad" : t.status === "running" ? "busy" : "plain";
  return <Badge tone={tone}>{TASK_STATUS[t.status] ?? t.status}</Badge>;
}

export function NowPage() {
  const { data, error } = useApi<Overview>("/overview");
  if (!data) return <Loading error={error} />;
  const slots = Array.from({ length: data.max_parallel }, (_, i) => data.running[i] ?? null);
  const waiting = data.blocked_until !== null && data.blocked_until * 1000 > Date.now();
  return (
    <>
      <Title note="同時に動かすエージェントは 2 つまで。画面は記録が変わると読み直す。">いま動いているもの</Title>
      <p data-testid="runner" className="mb-4 text-sm">
        {data.runner.alive ? (
          <Badge tone="good">ランナーは動いている</Badge>
        ) : (
          <Badge tone="bad">ランナーは止まっている</Badge>
        )}
        <span className="ml-2 text-muted">
          {data.runner.heartbeat === null
            ? "まだ一度も動いていない。"
            : data.runner.alive
              ? `最後の印 ${clock(data.runner.heartbeat)}。`
              : `最後の印 ${clock(data.runner.heartbeat)}。サーバーが起こし直す。`}
        </span>
      </p>
      {waiting && (
        <p className="mb-6 rounded-lg border border-wait/40 bg-wait-soft px-4 py-3 text-sm">
          {data.blocked_reason ?? "利用枠の上限"}。{clock(data.blocked_until)} まで新しい実行を起こさずに待っています。
        </p>
      )}
      <Section title="枠">
        <div className="grid grid-cols-2 gap-4">
          {slots.map((run, i) => (
            <div key={i} data-testid="slot" className="rounded-lg border border-border bg-surface p-4">
              <div className="text-xs text-muted">枠 {i + 1}</div>
              {run ? (
                <div className="mt-1">
                  <Link href={`/runs/${run.run_id}`} className="font-mono font-bold underline">
                    {run.run_id}
                  </Link>
                  <div className="mt-1 text-sm text-muted">
                    {run.role}・{clock(run.started_at)} から
                  </div>
                </div>
              ) : (
                <div className="mt-1 text-sm text-subtle">空き</div>
              )}
            </div>
          ))}
        </div>
      </Section>
      <Section title="タスク">
        <div className="overflow-x-auto">
        <table className="w-full table-fixed border-collapse text-sm">
          <thead>
            <tr className="border-b border-border-strong text-left text-muted">
              <th className="w-24 py-2">タスク</th>
              <th className="w-56 py-2">状態</th>
              <th className="py-2">ノード</th>
              <th className="w-32 py-2">依存先</th>
            </tr>
          </thead>
          <tbody>
            {data.tasks.map((t) => (
              <tr key={t.task_id} data-testid={`task-${t.task_id}`} className="border-b border-border align-top">
                <td className="py-2 font-mono">{t.task_id}</td>
                <td className="py-2">{statusOf(t)}</td>
                <td className="break-words py-2">
                  {t.nodes.map((n, i) => (
                    <span key={n} className={i < t.next_node ? "text-subtle" : i === t.next_node && t.status !== "done" ? "font-bold" : ""}>
                      {i > 0 && " → "}
                      {n}
                    </span>
                  ))}
                </td>
                <td className="py-2 font-mono text-muted">{t.deps.join("、") || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
</div>
      </Section>
    </>
  );
}
