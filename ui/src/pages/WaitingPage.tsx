import { useApi, type Waiting } from "../lib/api";
import { Link } from "../lib/router";
import { Badge, Loading, Title } from "./ui";

export function WaitingPage() {
  const { data, error } = useApi<Waiting[]>("/api/waiting");
  if (!data) return <Loading error={error} />;
  return (
    <>
      <Title note="規定の回数を超えても合格しなかったタスクと、同じ失敗の繰り返しで止まったタスク。">確認待ち</Title>
      {data.length === 0 ? (
        <p className="text-sm text-slate-600">確認待ちはありません。</p>
      ) : (
        <ol className="space-y-4">
          {data.map((w) => (
            <li key={w.task_id} data-testid={`waiting-${w.task_id}`} className="rounded border border-rose-200 bg-white p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold">{w.task_id}</span>
                {w.title && <span className="text-slate-700">{w.title}</span>}
                <Badge tone="bad">人の確認待ち</Badge>
                {w.node && <span className="text-sm text-slate-500">止まったノード：{w.node}</span>}
              </div>
              <p className="mt-2 text-sm">{w.reason}</p>
              {w.detail && (
                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded bg-slate-50 p-2 text-xs">
                  {w.detail}
                </pre>
              )}
              {w.notes.length > 0 && (
                <ul className="mt-2 list-disc pl-5 text-sm text-slate-700">
                  {w.notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              )}
              {w.last_run_id && (
                <p className="mt-2 text-sm">
                  最後の実行：
                  <Link href={`/runs/${encodeURIComponent(w.last_run_id)}`} className="text-sky-700 underline">
                    {w.last_run_id}
                  </Link>
                </p>
              )}
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
