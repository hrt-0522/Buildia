export const TASK_STATUS: Record<string, string> = {
  pending: "待ち",
  running: "動いている",
  done: "終わった",
  waiting_human: "人の確認待ち",
  waiting_input: "あなたの返事待ち",
};

export const VERDICT: Record<string, string> = {
  passed: "合格",
  out_of_scope: "範囲の外",
  agent_error: "エージェントの失敗",
  container_error: "コンテナの失敗",
  rate_limited: "利用枠の上限",
};

export const FAILURE_KIND: Record<string, string> = {
  out_of_scope: "範囲の外",
  agent_error: "エージェントの失敗",
  container_error: "コンテナの失敗",
  ci: "CI",
  ci_missing: "CI が始まらない",
  test: "テスト",
  lint: "lint",
  type: "型",
  tests_passed: "テストが先に落ちない",
  format: "書式",
  conflict_markers: "コンフリクトの印",
  review_output: "レビューの出力の形",
  plan: "計画",
  plan_output: "計画の出力の形",
  emulator_unsupported: "エミュレーターが未対応",
  tests_wrong: "テストが誤り（言い合いの上限）",
  not_actionable: "コードを直しても解決しない",
  plan_unreadable: "タスク一覧が読めない",
  validate: "設計物の形",
  merge: "マージ",
  github: "GitHub との通信",
};

export const RUN_STATUS: Record<string, string> = {
  running: "実行中",
  finished: "終了",
  interrupted: "中断",
};

export function clock(epochSeconds: number | null | undefined): string {
  if (epochSeconds == null) return "—";
  return new Date(epochSeconds * 1000).toLocaleTimeString("ja-JP", {
    hour12: false,
  });
}

export function seconds(value: number | null | undefined): string {
  if (value == null) return "—";
  if (value < 60) return `${value.toFixed(1)} 秒`;
  return `${Math.floor(value / 60)} 分 ${Math.round(value % 60)} 秒`;
}

export function duration(value: number | null | undefined): string {
  if (value == null) return "—";
  if (value < 3600) return seconds(value);
  const days = Math.floor(value / 86400);
  const hours = Math.floor((value % 86400) / 3600);
  if (days > 0) return `${days} 日 ${hours} 時間`;
  return `${hours} 時間 ${Math.round((value % 3600) / 60)} 分`;
}

export function megabytes(value: number | null | undefined): string {
  return value == null
    ? "—"
    : `${Math.round(value).toLocaleString("ja-JP")} MB`;
}

export function tokens(value: number | null | undefined): string {
  return value == null ? "—" : value.toLocaleString("ja-JP");
}

export function usd(value: number | null | undefined): string {
  return value == null ? "—" : `$${value.toFixed(3)}`;
}

export const IMPROVEMENT_VERDICT: Record<string, string> = {
  new: "改善項目にした",
  duplicate: "直している最中と同じ",
  repeat: "同じ失敗の繰り返し（人の確認待ち）",
  emulator_unsupported: "エミュレーター未対応",
  dependency_merged: "依存の更新をマージした",
  dependency_failed: "依存の更新で CI が落ちた（改善項目にした）",
  error: "改善項目にできなかった",
};

export function dateTime(epochSeconds: number | null | undefined): string {
  if (epochSeconds == null) return "—";
  return new Date(epochSeconds * 1000).toLocaleString("ja-JP", { hour12: false, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}
