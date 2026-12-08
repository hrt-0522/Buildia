import { useEffect, useState } from "react";
import { api } from "./base";

export type Task = { task_id: string; status: string; next_node: number; nodes: string[]; deps: string[]; blocked: boolean };

export type Run = {
  run_id: string;
  task_id: string;
  node_index: number;
  node_name: string;
  role: string;
  attempt: number;
  status: string;
  verdict: string | null;
  started_at: number;
  ended_at: number | null;
  resets_at: number | null;
  duration_s: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cache_creation_input_tokens: number | null;
  cache_read_input_tokens: number | null;
  cost_usd: number | null;
  memory_peak_mb: number | null;
};

export type TaskItem = {
  task_id: string;
  title: string;
  status: string;
  node: string | null;
  deps: string[];
  stack_on: string | null;
  blocked: boolean;
  branch: string;
  pr_number: number | null;
  issue_number: number | null;
  head_sha: string | null;
  attempt: number;
  rounds: number;
  reason: string;
};

export type Tasks = { tasks: TaskItem[]; repo_url: string | null };

export type Waiting = {
  task_id: string;
  title: string;
  node: string | null;
  reason: string;
  detail: string;
  notes: string[];
  pr_number: number | null;
  issue_number: number | null;
  last_run_id: string | null;
};

export type Failure = {
  task_id: string;
  fingerprint: string;
  kind: string;
  node: string;
  count: number;
  first_at: number;
  last_at: number;
  detail: string;
  fixed_by: { run_id: string; summary: string } | null;
};

export type RoleMetrics = {
  runs: number;
  passed: number;
  first_runs: number;
  first_passed: number;
  duration_s: number;
  input_tokens: number;
  output_tokens: number;
  cache_creation_input_tokens: number;
  cache_read_input_tokens: number;
  cost_usd: number;
  max_memory_peak_mb: number | null;
};

export type TaskMetrics = {
  task_id: string;
  runs: number;
  max_attempt: number;
  duration_s: number;
  cost_usd: number;
  tokens: number;
};

export type Feature = {
  feature_id: string;
  title: string;
  status: string;
  phases: { name: string; kind: string; state: "done" | "current" | "todo" }[];
  tasks: { total: number; done: number };
  pages: { name: string; label: string; available: boolean }[];
};

export type InterviewSummary = {
  interview_id: string;
  title: string;
  status: string;
  ready: boolean;
  feature_id: string | null;
};

export type InterviewDetail = InterviewSummary & {
  messages: { speaker: string; text: string; at: number }[];
  pending: string[];
  starting: boolean;
  draft: string | null;
};

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(api(path), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return (await res.json()) as T;
}

export type Overview = {
  tasks: Task[];
  running: Run[];
  blocked_until: number | null;
  blocked_reason: string | null;
  max_parallel: number;
  runner: { alive: boolean; heartbeat: number | null; pid: number | null };
};

// 状態か記録が変わったら増える数。画面はこれを見て読み直す（/api/events）
let version = 0;
const listeners = new Set<(v: number) => void>();
let source: EventSource | null = null;

function connect() {
  if (source || typeof EventSource === "undefined") return;
  source = new EventSource(api("/api/events"));
  source.addEventListener("changed", () => {
    version += 1;
    for (const l of listeners) l(version);
  });
}

export function useVersion(): number {
  const [v, setV] = useState(version);
  useEffect(() => {
    connect();
    listeners.add(setV);
    return () => {
      listeners.delete(setV);
    };
  }, []);
  return v;
}

export function useApi<T>(path: string): { data: T | null; error: string | null } {
  const v = useVersion();
  const [state, setState] = useState<{ data: T | null; error: string | null }>({ data: null, error: null });
  useEffect(() => {
    let alive = true;
    fetch(api(path))
      .then(async (res) => {
        if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
        return (await res.json()) as T;
      })
      .then((data) => alive && setState({ data, error: null }))
      .catch((e: unknown) => alive && setState((s) => ({ data: s.data, error: String(e) })));
    return () => {
      alive = false;
    };
  }, [path, v]);
  return state;
}

export type Improvement = {
  issue: number;
  title: string;
  verdict: string;
  kind: string;
  fingerprint: string;
  task_id: string | null;
  related: number | null;
  at: number;
  task_status: string | null;
};

export type Product = {
  name: string;
  title: string;
  repo_url: string | null;
  created_at: number;
  tasks: number;
  done: number;
  running: number;
  waiting: number;
  adopted: boolean;
  paused: { reason: string; at: number } | null;
};

export type Products = {
  products: Product[];
  creating: { name: string; title: string; adopt: string | null }[];
  fleet_alive: boolean;
};
