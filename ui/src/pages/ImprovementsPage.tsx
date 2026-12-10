import { type Improvement, type ProductDetail, useApi, useList } from "../lib/api";
import { clock, IMPROVEMENT_VERDICT, TASK_STATUS } from "../lib/format";
import { Badge, Loading, Title } from "./ui";

const TONE: Record<string, "good" | "bad" | "wait" | "busy" | "plain"> = {
  new: "busy",
  dependency_failed: "busy",
  dependency_merged: "good",
  duplicate: "plain",
  repeat: "bad",
  emulator_unsupported: "wait",
  error: "bad",
};

function IssueLink({ n, repo }: { n: number; repo: string | null }) {
  if (!repo) return <span>#{n}</span>;
  return (
    <a href={`${repo}/issues/${n}`} className="text-sky-700 underline" target="_blank" rel="noreferrer">
      #{n}
    </a>
  );
}

export function ImprovementsPage() {
  const { data, error } = useList<Improvement>("/improvements");
  const product = useApi<ProductDetail>("");
  if (!data || !product.data) return <Loading error={error ?? product.error} />;
  const repo = product.data.repo_url;
  return (
    <>
      <Title note="プロダクトの Issue（ラベル baton）と Dependabot の PR を、プログラムが仕分けた結果。新しい失敗だけを改善項目にして直す。">
        改善項目
      </Title>
      {data.length === 0 ? (
        <p className="text-sm text-slate-600">まだ入口の Issue はありません。</p>
      ) : (
        <ol className="space-y-3">
          {data.map((r) => (
            <li key={r.issue} data-testid="improvement" className="rounded border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <IssueLink n={r.issue} repo={repo} />
                <span className="font-bold break-all">{r.title}</span>
                <Badge tone={TONE[r.verdict] ?? "plain"}>{IMPROVEMENT_VERDICT[r.verdict] ?? r.verdict}</Badge>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-600">
                <span>種類 {r.kind}</span>
                {r.fingerprint && <span className="font-mono">{r.fingerprint}</span>}
                {r.task_id && (
                  <span>
                    タスク <span className="font-bold text-slate-800">{r.task_id}</span>
                    {r.task_status && <span className="ml-1">（{TASK_STATUS[r.task_status] ?? r.task_status}）</span>}
                  </span>
                )}
                {r.related !== null && (
                  <span>
                    つながる前の Issue <IssueLink n={r.related} repo={repo} />
                  </span>
                )}
                <span>{clock(r.at)}</span>
              </div>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
