import { describe, expect, it } from "vitest";
import { layoutTrace, type SpanData } from "./timeline";

const span = (id: string, parent: string | null, start: number, end: number | null, name = id): SpanData => ({
  trace_id: "t",
  span_id: id,
  parent_span_id: parent,
  name,
  start_ns: start,
  end_ns: end,
  status: "ok",
  attributes: {},
});

describe("layoutTrace", () => {
  it("orders spans as a tree and places bars as percentages of the whole trace", () => {
    const rows = layoutTrace(
      [span("r1", "t1", 20, 60), span("p", null, 0, 100), span("t1", "p", 10, 90), span("r2", "t1", 60, 80)],
      100,
    );
    expect(rows.map((r) => [r.span.span_id, r.depth])).toEqual([
      ["p", 0],
      ["t1", 1],
      ["r1", 2],
      ["r2", 2],
    ]);
    expect(rows[2]).toMatchObject({ leftPct: 20, widthPct: 40 });
  });

  it("draws an unfinished span up to now", () => {
    const rows = layoutTrace([span("p", null, 0, null)], 50);
    expect(rows[0]).toMatchObject({ leftPct: 0, widthPct: 100, running: true });
  });

  it("keeps very short spans visible", () => {
    const rows = layoutTrace([span("p", null, 0, 1000), span("r", "p", 10, 10)], 1000);
    expect(rows[1]!.widthPct).toBeGreaterThan(0);
  });
});
