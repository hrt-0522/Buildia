import { useEffect, useState } from "react";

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
  source = new EventSource("/api/events");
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
    fetch(path)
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
