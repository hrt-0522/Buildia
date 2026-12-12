import { type Failure, useList } from "../lib/api";
import { clock, FAILURE_KIND } from "../lib/format";
import { Link } from "../lib/router";
import { Badge, Loading, Title } from "./ui";

export function FailuresPage() {
  const { data, error } = useList<Failure>("/failures");
  if (!data) return <Loading error={error} />;
  return (
    <>
      <Title note="タスクとフィンガープリント（失敗の種類と中身から作る印）ごとにまとめる。同じ印が 2 回続くと、人の確認待ちになる。">
        失敗
      </Title>
      {data.length === 0 ? (
        <p className="text-sm text-muted">失敗はありません。</p>
      ) : (
        <ol className="space-y-3">
          {data.map((f) => (
            <li key={`${f.task_id}-${f.fingerprint}`} data-testid="failure" className="rounded-lg border border-border bg-surface p-4">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-bold">{f.task_id}</span>
                <span className="text-muted">{f.node}</span>
                <Badge tone="plain">{FAILURE_KIND[f.kind] ?? f.kind}</Badge>
                <span className="font-mono text-xs text-muted">{f.fingerprint}</span>
                <span>{f.count} 回</span>
                <span className="text-muted">最後 {clock(f.last_at)}</span>
                {f.fixed_by ? <Badge tone="good">直った</Badge> : <Badge tone="bad">直っていない</Badge>}
              </div>
              <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-surface-2 p-2 text-xs">
                {f.detail}
              </pre>
              {f.fixed_by && (
                <p className="mt-2 text-sm">
                  直した実行：
                  <Link href={`/runs/${encodeURIComponent(f.fixed_by.run_id)}`} className="text-accent hover:underline">
                    {f.fixed_by.run_id}
                  </Link>
                  {f.fixed_by.summary && <span className="ml-2 text-muted">{f.fixed_by.summary}</span>}
                </p>
              )}
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
