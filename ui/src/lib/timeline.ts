// トレースの時間軸：スパンを親子の順に並べ、トレース全体に対する位置と幅を % で出す（横に溢れない）

export type SpanData = {
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  name: string;
  start_ns: number;
  end_ns: number | null;
  status: "unset" | "ok" | "error";
  attributes: Record<string, string | number | boolean>;
  links?: { trace_id: string; span_id: string }[];
};

export type Row = { span: SpanData; depth: number; leftPct: number; widthPct: number; running: boolean };

const MIN_WIDTH_PCT = 0.4;

export function layoutTrace(spans: SpanData[], nowNs: number): Row[] {
  if (spans.length === 0) return [];
  const ends = spans.map((s) => s.end_ns ?? nowNs);
  const start = Math.min(...spans.map((s) => s.start_ns));
  const end = Math.max(...ends);
  const total = Math.max(end - start, 1);
  const ids = new Set(spans.map((s) => s.span_id));
  const children = new Map<string | null, SpanData[]>();
  for (const s of spans) {
    const parent = s.parent_span_id !== null && ids.has(s.parent_span_id) ? s.parent_span_id : null;
    children.set(parent, [...(children.get(parent) ?? []), s]);
  }
  const rows: Row[] = [];
  const visit = (parent: string | null, depth: number) => {
    const kids = (children.get(parent) ?? []).sort((a, b) => a.start_ns - b.start_ns);
    for (const s of kids) {
      const spanEnd = s.end_ns ?? nowNs;
      const leftPct = ((s.start_ns - start) / total) * 100;
      const widthPct = Math.min(Math.max(((spanEnd - s.start_ns) / total) * 100, MIN_WIDTH_PCT), 100 - leftPct);
      rows.push({ span: s, depth, leftPct, widthPct, running: s.end_ns === null });
      visit(s.span_id, depth + 1);
    }
  };
  visit(null, 0);
  return rows;
}
