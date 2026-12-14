import type { Failure, Feature, Improvement, InterviewSummary, OverviewTask, Waiting } from "./schema";

// 概要のループの図とあなたの番（ADR 0108）。API の答えを並べ替えて数えるだけで、判断はしない

export type StageState = "idle" | "busy" | "wait" | "done";

export type Stage = {
  key: "interview" | "design" | "build" | "merge" | "improve";
  title: string;
  roles: { name: string; does: string }[];
  summary: string;
  state: StageState;
  href: string;
  link: string;
};

type LoopInput = {
  interviews: InterviewSummary[];
  features: Feature[];
  tasks: OverviewTask[];
  running: number;
  maxParallel: number;
  improvements: Improvement[];
  failures: Failure[];
  waiting: Waiting[];
};

const HUMAN_WAIT = new Set(["waiting_input", "waiting_human"]);

export function loopStages(input: LoopInput): Stage[] {
  const { interviews, features, tasks } = input;
  const talking = interviews.filter((i) => i.status !== "done").length;
  const yourTalk = interviews.filter((i) => HUMAN_WAIT.has(i.status)).length;
  const featuresDone = features.filter((f) => f.status === "done").length;
  const featuresWaiting = features.filter((f) => HUMAN_WAIT.has(f.status)).length;
  const tasksDone = tasks.filter((t) => t.status === "done").length;
  const tasksWaiting = tasks.filter((t) => HUMAN_WAIT.has(t.status)).length;
  const tasksRunning = tasks.filter((t) => t.status === "running").length;
  const openFailures = input.failures.filter((f) => f.fixed_by === null).length;
  const openImprovements = input.improvements.filter((i) => i.task_status !== "done").length;

  return [
    {
      key: "interview",
      title: "要求定義",
      roles: [{ name: "聞き手", does: "あなたと話して要求を書く" }],
      summary:
        interviews.length === 0
          ? "対話はまだありません。"
          : `対話 ${interviews.length} 件のうち、続いているもの ${talking}・あなたの返事待ち ${yourTalk}。`,
      state: yourTalk > 0 ? "wait" : talking > 0 ? "busy" : interviews.length > 0 ? "done" : "idle",
      href: "/interviews",
      link: "対話を見る・始める",
    },
    {
      key: "design",
      title: "設計と計画",
      roles: [
        { name: "要件・設計の役", does: "要件定義と基本設計を書く" },
        { name: "レビュー役", does: "書いたものを確かめる" },
        { name: "計画役", does: "タスクに分ける" },
      ],
      summary:
        features.length === 0 ? "機能はまだありません。" : `機能 ${features.length} のうち、終わった ${featuresDone}。`,
      state: featuresWaiting > 0 ? "wait" : features.length === 0 ? "idle" : featuresDone === features.length ? "done" : "busy",
      href: "/features",
      link: "機能と設計物を見る",
    },
    {
      key: "build",
      title: "実装",
      roles: [
        { name: "テスト役", does: "先に落ちるテストを書く" },
        { name: "実装役", does: "テストが通るまで直す" },
        { name: "関門", does: "CI とプログラムが合否を決める" },
      ],
      summary:
        tasks.length === 0
          ? "タスクはまだありません。"
          : `タスク ${tasksDone} / ${tasks.length} が終わった。動いている枠 ${input.running} / ${input.maxParallel}。`,
      state: tasksWaiting > 0 ? "wait" : tasksRunning > 0 || input.running > 0 ? "busy" : tasks.length > 0 && tasksDone === tasks.length ? "done" : tasks.length > 0 ? "busy" : "idle",
      href: "/tasks",
      link: "タスクの図を見る",
    },
    {
      key: "merge",
      title: "マージ",
      roles: [{ name: "関門", does: "main を取り込み、CI が通れば squash マージ" }],
      summary: tasks.length === 0 ? "マージしたものはまだありません。" : `main に入ったタスク ${tasksDone}。`,
      state: tasks.length > 0 && tasksDone === tasks.length ? "done" : tasksDone > 0 ? "busy" : "idle",
      href: "/runs",
      link: "実行の一覧を見る",
    },
    {
      key: "improve",
      title: "改善",
      roles: [{ name: "仕分け役", does: "失敗と知らせを改善項目にする" }],
      summary: `改善項目 ${input.improvements.length}（残り ${openImprovements}）・直っていない失敗 ${openFailures}。`,
      state: openFailures > 0 ? "wait" : openImprovements > 0 ? "busy" : input.improvements.length > 0 ? "done" : "idle",
      href: "/improvements",
      link: "改善項目を見る",
    },
  ];
}

export type TurnItem = { key: string; text: string; detail: string; href: string };

// あなたの番：人が手を動かすと先へ進むもの
export function yourTurn({ waiting, interviews }: { waiting: Waiting[]; interviews: InterviewSummary[] }): TurnItem[] {
  return [
    ...waiting.map((w) => ({
      key: `task-${w.task_id}`,
      text: `タスク ${w.task_id}${w.title ? `「${w.title}」` : " "}を確かめる`,
      detail: w.reason,
      href: "/waiting",
    })),
    ...interviews
      .filter((i) => HUMAN_WAIT.has(i.status))
      .map((i) => ({
        key: `interview-${i.interview_id}`,
        text: `対話「${i.title}」に答える`,
        detail: i.status === "waiting_input" ? "聞き手があなたの返事を待っています" : "聞き手が答えられず止まりました",
        href: `/interviews/${encodeURIComponent(i.interview_id)}`,
      })),
  ];
}
