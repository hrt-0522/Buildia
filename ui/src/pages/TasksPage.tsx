import { type ProductDetail, type TaskItem, useApi, useList } from "../lib/api";
import { TASK_STATUS } from "../lib/format";
import { layout } from "../lib/graph";
import { Badge, Loading, Title } from "./ui";

const W = 210;
const H = 112;
const GAP_X = 56;
const GAP_Y = 20;

function tone(t: TaskItem) {
  if (t.blocked) return "plain" as const;
  if (t.status === "done") return "good" as const;
  if (t.status === "waiting_human") return "bad" as const;
  if (t.status === "running") return "busy" as const;
  return "plain" as const;
}

function Card({ t, repo }: { t: TaskItem; repo: string | null }) {
  return (
    <div className="flex h-full flex-col gap-1 rounded-lg border border-border-strong bg-surface p-2 text-xs shadow-sm">
      <div className="flex items-center justify-between gap-1">
        <span className="font-bold">{t.task_id}</span>
        <Badge tone={tone(t)}>{t.blocked ? "止まっている" : (TASK_STATUS[t.status] ?? t.status)}</Badge>
      </div>
      {t.title && <div className="truncate text-muted">{t.title}</div>}
      <div className="truncate text-muted">
        {t.status === "done" ? "" : `ノード：${t.node ?? "—"}・試行 ${t.attempt}`}
      </div>
      <div className="mt-auto flex items-center justify-between text-muted">
        <span className="truncate">{t.stack_on ? `${t.stack_on} に積む` : t.branch}</span>
        {t.pr_number !== null &&
          (repo ? (
            <a className="text-accent hover:underline" href={`${repo}/pull/${t.pr_number}`}>
              PR #{t.pr_number}
            </a>
          ) : (
            <span>PR #{t.pr_number}</span>
          ))}
      </div>
    </div>
  );
}

export function TasksPage() {
  const { data, error } = useList<TaskItem>("/tasks");
  const product = useApi<ProductDetail>("");
  if (!data || !product.data) return <Loading error={error ?? product.error} />;
  const repo = product.data.repo_url;
  const placed = layout(data.map((t) => ({ id: t.task_id, deps: t.deps })));
  const at = new Map(placed.map((p) => [p.id, p]));
  const cols = Math.max(0, ...placed.map((p) => p.col)) + 1;
  const rows = Math.max(0, ...placed.map((p) => p.row)) + 1;
  const width = cols * W + (cols - 1) * GAP_X;
  const height = rows * H + (rows - 1) * GAP_Y;
  const x = (col: number) => col * (W + GAP_X);
  const y = (row: number) => row * (H + GAP_Y);
  return (
    <>
      <Title note="左から右へ、依存先 → 依存するタスク。点線は、積む先（マージを待たずに、そのブランチの上で始める）。">
        タスクの図
      </Title>
      {data.length === 0 ? (
        <p className="text-sm text-muted">タスクはまだありません。</p>
      ) : (
        <div className="overflow-x-auto pb-2">
          <div className="relative" style={{ width, height }}>
            <svg className="absolute inset-0" width={width} height={height} aria-hidden="true">
              {data.flatMap((t) =>
                t.deps
                  .filter((d) => at.has(d))
                  .map((d) => {
                    const from = at.get(d)!;
                    const to = at.get(t.task_id)!;
                    const x1 = x(from.col) + W;
                    const y1 = y(from.row) + H / 2;
                    const x2 = x(to.col);
                    const y2 = y(to.row) + H / 2;
                    const mid = (x1 + x2) / 2;
                    return (
                      <path
                        key={`${d}-${t.task_id}`}
                        data-testid="graph-edge"
                        data-from={d}
                        data-to={t.task_id}
                        d={`M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`}
                        fill="none"
                        stroke="var(--border-strong)"
                        strokeWidth={1.5}
                        strokeDasharray={t.stack_on === d ? "4 3" : undefined}
                      />
                    );
                  }),
              )}
            </svg>
            {data.map((t) => {
              const p = at.get(t.task_id)!;
              return (
                <div
                  key={t.task_id}
                  data-testid="graph-task"
                  data-task={t.task_id}
                  className="absolute"
                  style={{ left: x(p.col), top: y(p.row), width: W, height: H }}
                >
                  <Card t={t} repo={repo} />
                </div>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}
