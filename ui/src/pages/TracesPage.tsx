import { useApi } from "../lib/api";
import { seconds, VERDICT } from "../lib/format";
import { layoutTrace, type SpanData } from "../lib/timeline";
import { Loading, Section, Title } from "./ui";

type Trace = { trace_id: string; name: string; spans: SpanData[] };

const BAR: Record<string, string> = { good: "bg-emerald-500", bad: "bg-rose-500", wait: "bg-amber-400", busy: "bg-sky-500" };

// 利用枠の上限は失敗ではないので、待ちの色にする
function tone(span: SpanData): string {
  if (span.attributes.verdict === "rate_limited") return "wait";
  if (span.status === "ok") return "good";
  if (span.status === "error") return "bad";
  return "busy";
}

export function TracesPage() {
  const { data, error } = useApi<Trace[]>("/api/traces");
  if (!data) return <Loading error={error} />;
  const now = Date.now() * 1e6;
  return (
    <>
      <Title note="計画 → タスク → 実行。棒の長さは、計画全体に対する時間。緑は合格、赤は不合格、黄は利用枠の上限で待った実行、青は動いている。">
        トレース
      </Title>
      {data.length === 0 && <p className="text-sm text-slate-500">まだトレースはありません。</p>}
      {data.map((t) => (
        <Section key={t.trace_id} title={t.name}>
          <div className="rounded border border-slate-200 bg-white p-4">
            {layoutTrace(t.spans, now).map((row) => {
              const end = row.span.end_ns ?? now;
              const verdict = row.span.attributes.verdict;
              return (
                <div key={row.span.span_id} className="grid grid-cols-[14rem_1fr] items-center gap-3 py-1 text-xs">
                  <div className="truncate font-mono" style={{ paddingLeft: `${row.depth}rem` }} title={row.span.name}>
                    {row.span.name}
                  </div>
                  <div className="relative h-4">
                    <div
                      data-testid="span-bar"
                      data-name={row.span.name}
                      data-tone={tone(row.span)}
                      title={`${row.span.name}・${seconds((end - row.span.start_ns) / 1e9)}${verdict ? `・${VERDICT[String(verdict)] ?? verdict}` : ""}`}
                      className={`absolute top-0 h-4 rounded ${BAR[tone(row.span)]} ${row.running ? "animate-pulse" : ""}`}
                      style={{ left: `${row.leftPct}%`, width: `${row.widthPct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </Section>
      ))}
    </>
  );
}
