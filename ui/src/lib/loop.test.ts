import { describe, expect, it } from "vitest";
import { loopStages, yourTurn } from "./loop";

const empty = { interviews: [], features: [], tasks: [], running: 0, maxParallel: 2, improvements: [], failures: [], waiting: [] };

describe("概要のループの図", () => {
  it("5 つの段を、左から順に並べる", () => {
    const stages = loopStages(empty);
    expect(stages.map((s) => s.key)).toEqual(["interview", "design", "build", "merge", "improve"]);
    expect(stages.every((s) => s.state === "idle")).toBe(true);
  });

  it("人の返事を待つ対話があれば、要求定義の段は待ち", () => {
    const stages = loopStages({
      ...empty,
      interviews: [{ interview_id: "i1", title: "数える", status: "waiting_input", ready: false, feature_id: null }],
    });
    expect(stages[0]!.state).toBe("wait");
  });

  it("動いているタスクがあれば実装の段は動いている。全部終われば済み", () => {
    const task = (id: string, status: string) => ({ task_id: id, status, next_node: 0, nodes: ["impl"], deps: [], blocked: false });
    const busy = loopStages({ ...empty, tasks: [task("T1", "running"), task("T2", "done")], running: 1 });
    expect(busy[2]!.state).toBe("busy");
    expect(busy[2]!.summary).toContain("1 / 2");
    const done = loopStages({ ...empty, tasks: [task("T1", "done")] });
    expect(done[3]!.state).toBe("done");
  });
});

describe("あなたの番", () => {
  it("確認待ちのタスクと、返事を待つ対話を集める", () => {
    const items = yourTurn({
      waiting: [{ task_id: "T3", title: "足す", node: "impl", reason: "3 回落ちた", detail: "", notes: [], pr_number: null, issue_number: null, last_run_id: null }],
      interviews: [
        { interview_id: "i1", title: "数える", status: "waiting_input", ready: false, feature_id: null },
        { interview_id: "i2", title: "済んだ", status: "done", ready: true, feature_id: "F1" },
      ],
    });
    expect(items.map((i) => i.href)).toEqual(["/waiting", "/interviews/i1"]);
    expect(items[0]!.text).toContain("T3");
  });
});
