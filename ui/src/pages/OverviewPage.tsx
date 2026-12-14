import { Card } from "../components/Card";
import { DataTable } from "../components/DataTable";
import { Icon } from "../components/Icon";
import {
  type Failure,
  type Feature,
  type Improvement,
  type InterviewSummary,
  type Overview,
  useApi,
  useList,
  type Waiting,
} from "../lib/api";
import { clock, TASK_STATUS } from "../lib/format";
import { loopStages, type Stage, type StageState, yourTurn } from "../lib/loop";
import { Link } from "../lib/router";
import { Badge, LINK, Loading, Title } from "./ui";

// アプリの概要（ハブ）：あなたの番・ループの図・枠・タスク（ADR 0108。Evertome の本の概要にならう）

type Task = Overview["tasks"][number];

function statusOf(t: Task) {
  if (t.blocked) return <Badge tone="plain">止まっている（依存先が人の確認待ち）</Badge>;
  const tone = t.status === "done" ? "good" : t.status === "waiting_human" ? "bad" : t.status === "running" ? "busy" : "plain";
  return <Badge tone={tone}>{TASK_STATUS[t.status] ?? t.status}</Badge>;
}

const STATE: Record<StageState, { label: string; tone: "good" | "busy" | "wait" | "plain" }> = {
  done: { label: "済み", tone: "good" },
  busy: { label: "進んでいる", tone: "busy" },
  wait: { label: "あなたの番", tone: "wait" },
  idle: { label: "まだ", tone: "plain" },
};

function StageCard({ stage, index }: { stage: Stage; index: number }) {
  const s = STATE[stage.state];
  const loopBack = stage.key === "improve";
  return (
    <li
      data-testid="stage"
      data-key={stage.key}
      data-state={stage.state}
      className={`flex min-w-0 flex-col rounded-lg border bg-canvas p-3 ${
        stage.state === "wait" ? "border-wait/60" : loopBack ? "border-dashed border-border-strong" : "border-border"
      }`}
    >
      <div className="flex items-center gap-2">
        <span className="text-xs text-subtle tabular-nums">{index + 1}</span>
        <h3 className="min-w-0 flex-1 truncate text-[13px] font-semibold">{stage.title}</h3>
        <Badge tone={s.tone}>{s.label}</Badge>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-muted">{stage.summary}</p>
      <ul className="mt-3 space-y-1.5">
        {stage.roles.map((r) => (
          <li key={r.name} className="rounded-md bg-surface-2 px-2 py-1.5">
            <div className="text-xs font-medium">{r.name}</div>
            <div className="text-[11px] leading-snug text-muted">{r.does}</div>
          </li>
        ))}
      </ul>
      {loopBack && <p className="mt-2 text-[11px] leading-snug text-subtle">改善項目は新しいタスクになり、実装の段へ戻ります。</p>}
      <Link href={stage.href} className={`mt-auto inline-flex items-center gap-1 pt-3 text-xs ${LINK}`}>
        {stage.link}
        <Icon name="chevronRight" size={12} />
      </Link>
    </li>
  );
}

export function OverviewPage() {
  const overview = useApi<Overview>("/overview");
  const interviews = useList<InterviewSummary>("/interviews");
  const features = useList<Feature>("/features");
  const waiting = useList<Waiting>("/waiting");
  const improvements = useList<Improvement>("/improvements");
  const failures = useList<Failure>("/failures");
  const data = overview.data;
  if (!data) return <Loading error={overview.error} />;

  const stages = loopStages({
    interviews: interviews.data ?? [],
    features: features.data ?? [],
    tasks: data.tasks,
    running: data.running.length,
    maxParallel: data.max_parallel,
    improvements: improvements.data ?? [],
    failures: failures.data ?? [],
    waiting: waiting.data ?? [],
  });
  const turn = yourTurn({ waiting: waiting.data ?? [], interviews: interviews.data ?? [] });
  const slots = Array.from({ length: data.max_parallel }, (_, i) => data.running[i] ?? null);

  return (
    <>
      <Title note="このアプリの今。あなたの番、ループのどこまで進んだか、動いている枠とタスク。画面は記録が変わると読み直す。">概要</Title>

      {turn.length > 0 && (
        <section data-testid="your-turn" aria-labelledby="your-turn-title" className="mb-6 rounded-lg border border-wait/60 bg-wait-soft/40">
          <h2 id="your-turn-title" className="flex items-center gap-2 px-4 pt-3 text-[13px] font-semibold">
            <Icon name="inbox" size={15} className="text-wait" />
            あなたの番
            <span className="text-wait tabular-nums">{turn.length}</span>
          </h2>
          <ul className="px-2 pt-1 pb-2">
            {turn.map((t) => (
              <li key={t.key}>
                <Link href={t.href} className="flex items-center gap-3 rounded-md px-2 py-2 hover:bg-surface-hover/60">
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px]">{t.text}</span>
                    <span className="block truncate text-xs text-muted">{t.detail}</span>
                  </span>
                  <Icon name="chevronRight" size={14} className="text-subtle" />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Card className="mb-6">
        <h2 className="text-[15px] font-semibold">Buildia のループ</h2>
        <p className="mt-1 text-xs text-muted">
          エージェントが左から順に進めます。合否は CI とプログラムが決め、落ちたら同じ段で直します。人が要るのは、要求定義の返事と確認待ちだけです。
        </p>
        <ol className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {stages.map((s, i) => (
            <StageCard key={s.key} stage={s} index={i} />
          ))}
        </ol>
      </Card>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <Card title={`枠（同時に ${data.max_parallel} つまで）`}>
          <ul className="space-y-3">
            {slots.map((run, i) => (
              <li key={i} data-testid="slot" className="rounded-md border border-border bg-canvas px-3 py-2.5">
                <div className="flex items-center gap-2 text-xs text-muted">
                  <span>枠 {i + 1}</span>
                  {run ? <Badge tone="busy">動いている</Badge> : <Badge tone="plain">空き</Badge>}
                </div>
                {run && (
                  <div className="mt-1">
                    <Link href={`/runs/${encodeURIComponent(run.run_id)}`} className={`font-mono text-[13px] ${LINK}`}>
                      {run.run_id}
                    </Link>
                    <div className="mt-0.5 text-xs text-muted">
                      {run.role}・{clock(run.started_at)} から
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
        <section aria-label="タスク">
          <DataTable
            caption="タスク"
            rows={data.tasks}
            rowKey={(t) => t.task_id}
            rowTestId={(t) => `task-${t.task_id}`}
            empty={{ title: "タスクはまだありません", text: "要求定義の対話から機能を始めると、計画役がタスクに分けます。" }}
            columns={[
              { key: "id", label: "タスク", render: (t) => t.task_id, sort: (t) => t.task_id, mono: true, width: "6rem" },
              { key: "status", label: "状態", render: statusOf, sort: (t) => t.status, width: "14rem" },
              {
                key: "nodes",
                label: "ノード",
                render: (t) =>
                  t.nodes.map((n, i) => (
                    <span key={`${n}-${i}`} className={i < t.next_node ? "text-subtle" : i === t.next_node && t.status !== "done" ? "font-semibold" : ""}>
                      {i > 0 && " → "}
                      {n}
                    </span>
                  )),
              },
              { key: "deps", label: "依存先", render: (t) => t.deps.join("、") || "—", mono: true, width: "6rem" },
            ]}
          />
        </section>
      </div>
    </>
  );
}
