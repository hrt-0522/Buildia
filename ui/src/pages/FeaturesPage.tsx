import { withBase } from "../lib/base";
import { type Feature, useList } from "../lib/api";
import { TASK_STATUS } from "../lib/format";
import { Badge, Loading, Title } from "./ui";

const PHASE: Record<string, string> = {
  requirements: "要件定義",
  "requirements-check": "タスク一覧の検査",
  "requirements-review": "要件レビュー",
  design: "基本設計",
  "design-review": "基本設計レビュー",
  foundation: "土台",
  "project-check": "土台の検査",
  pr: "PR",
  ci: "CI",
  sync: "main の取り込み",
  merge: "マージ",
  plan: "計画",
};

const DOT: Record<string, string> = {
  done: "bg-emerald-500",
  current: "bg-sky-500 ring-4 ring-sky-100",
  todo: "bg-slate-300",
};

export function FeaturesPage() {
  const { data, error } = useList<Feature>("/features");
  if (!data) return <Loading error={error} />;
  return (
    <>
      <Title note="機能ごとのフェーズの進み具合と、設計物（HTML）。設計物は、main に入る前は作業中のものを出す。">機能</Title>
      {data.length === 0 ? (
        <p className="text-sm text-slate-600">機能はまだありません。</p>
      ) : (
        <ol className="space-y-6">
          {data.map((f) => (
            <li key={f.feature_id} data-testid={`feature-${f.feature_id}`} className="rounded border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold">{f.feature_id}</span>
                <span>{f.title}</span>
                <Badge tone={f.status === "done" ? "good" : f.status === "waiting_human" ? "bad" : "busy"}>
                  {TASK_STATUS[f.status] ?? f.status}
                </Badge>
                <span className="text-sm text-slate-600">
                  タスク {f.tasks.done} / {f.tasks.total} 終わった
                </span>
              </div>
              <ol className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-xs">
                {f.phases.map((p) => (
                  <li key={p.name} data-state={p.state} className="flex items-center gap-1.5">
                    <span className={`inline-block h-2.5 w-2.5 rounded-full ${DOT[p.state]}`} />
                    {PHASE[p.name] ?? p.name}
                  </li>
                ))}
              </ol>
              <p className="mt-3 flex flex-wrap gap-3 text-sm">
                {f.pages.map((p) =>
                  p.available ? (
                    <a key={p.name} className="text-sky-700 underline" href={withBase(`/site/${f.feature_id}/${p.name}.html`)}>
                      {p.label}
                    </a>
                  ) : (
                    <span key={p.name} className="text-slate-400">
                      {p.label}（まだ無い）
                    </span>
                  ),
                )}
              </p>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
