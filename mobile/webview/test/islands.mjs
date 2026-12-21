import { test } from "node:test";
import assert from "node:assert/strict";
import { Portal } from "../portal.ts";
import { checkView } from "../islands.ts";

const prompt = "四人で謎解きがしたい";
const ticket = { attempt: "a".repeat(24), token: "b".repeat(42) + "A", remainingMs: 300000 };
const first = {
  version: 1,
  islands: [..."ABCDE"].map((id, i) => ({
    id,
    animal: ["dog", "cat", "fox", "rabbit", "bear"][i],
    plant: ["pine", "rose", "palm", "sunflower", "cactus"][i],
  })),
  turn: 1,
  choices: ["animal", "plant"],
  clues: [],
};
const second = { ...first, turn: 2, clues: [{ kind: "animal", mark: "fox" }] };
const ok = (view = first, revision = 1, remainingMs = 300000) =>
  Response.json({ revision, remainingMs, view });
const fail = (status) => new Response("", { status });

function setup(reply, random = () => crypto.getRandomValues(new Uint8Array(32))) {
  let now = 0;
  const calls = [],
    records = [];
  const p = new Portal(
    "https://example.org",
    false,
    async (url, init) => {
      const body = init.body && JSON.parse(init.body);
      calls.push({ method: init.method, body });
      if (init.method === "DELETE") return new Response(null, { status: 204 });
      return reply(init.method, body);
    },
    () => now,
    () => {},
    () => false,
    (m) => records.push(m),
    random,
  );
  return {
    p,
    calls,
    records,
    time: (n) => {
      now = n;
      p.tick();
    },
  };
}
test("公開範囲、版、手番、素材、証拠の重複を拒否", () => {
  for (const mutate of [
    (v) => (v.token = "secret"),
    (v) => (v.islands[0].answer = true),
    (v) => (v.version = 2),
    (v) => (v.turn = 1),
    (v) => (v.clues[0].kind = "plant"),
    (v) => (v.clues[0].mark = "x"),
    (v) => (v.islands[0].animal = "fox"),
    (v) => v.choices.push("A"),
    (v) => (v.correct = false),
    (v) => v.clues.push({ kind: "plant", mark: "palm" }) && v.turn++,
  ]) {
    const bad = structuredClone(second);
    mutate(bad);
    assert.throws(() => checkView(bad));
  }
});
test("予約再送、編集、遅着、残りを引き継ぎ、中断", async () => {
  let count = 0,
    resolve;
  const { p, calls, time } = setup((method) => {
    if (method === "POST") {
      if (!count++) throw Error();
      return Response.json(ticket);
    }
    if (method === "GET") return Response.json({ revision: 0, view: null, remainingMs: 240000 });
    if (!resolve) return new Promise((r) => (resolve = r));
    return ok();
  });
  await p.send(prompt);
  time(60000);
  const pending = p.retry();
  await new Promise((r) => setImmediate(r));
  assert.deepEqual(calls[0].body, calls[1].body);
  p.edit();
  await p.send("4人で謎解き");
  const current = p.island;
  assert.ok(current);
  resolve(ok(second));
  await pending;
  assert.equal(p.island, current);
  assert.equal(p.remaining, 240);
  time(300000);
  assert.equal(p.error, "budget");
  assert.equal(p.island, undefined);
  assert.equal(calls.at(-1).method, "DELETE");
});
test("乱数を取得できなければ送信しない", async () => {
  const { p, calls } = setup(
    () => assert.fail(),
    () => {
      throw Error();
    },
  );
  await p.send(prompt);
  assert.equal(calls.length, 0);
  assert.equal(p.phase, "failed");
});

test("調査の連打と通信断、同じ操作の再送と上限、古い通知", async () => {
  let tries = 0;
  const { p, calls, records, time } = setup((method, body) => {
    if (body?.retry) return Response.json(ticket);
    if (method === "PUT") return ok(first, 1, 200000);
    if (++tries === 1) throw Error();
    return ok(second, 2);
  });
  await p.send(prompt);
  const old = p.island;
  old.ready();
  await Promise.all([old.choose("animal"), old.choose("plant")]);
  assert.equal(p.phase, "resend");
  time(60000);
  await p.retry();
  assert.equal(p.remaining, 140);
  assert.equal(calls.length, 4);
  assert.deepEqual(calls[2].body, calls[3].body);
  assert.match(calls[2].body.operation, /^[a-f0-9]{64}$/);
  assert.equal(p.phase, "applying");
  p.island.applied();
  assert.equal(p.phase, "playing");
  assert.equal(p.canEdit, false);
  assert.doesNotMatch(JSON.stringify(records), /token|operation|retry":"/);
  p.end();
  old.ready();
  await old.choose("plant");
  assert.equal(p.phase, "input");
});
test("409 は照合して停止。資格切れや混入も画面を残さない", async () => {
  for (const code of [409, 401, "map", "clue", "secret", "revision"]) {
    const { p, calls } = setup((method, body) => {
      if (body?.retry) return Response.json(ticket);
      if (method === "PUT") return ok();
      if (method === "GET") return ok(second, 2);
      if (typeof code === "number") return fail(code);
      const v = structuredClone(second);
      if (code === "map")
        [v.islands[0].animal, v.islands[1].animal] = [v.islands[1].animal, v.islands[0].animal];
      if (code === "clue") v.clues = [{ kind: "plant", mark: "pine" }];
      if (code === "secret") v.token = "private";
      return ok(v, code === "revision" ? 3 : 2);
    });
    await p.send(prompt);
    p.island.ready();
    await p.island.choose("animal");
    assert.equal(p.island, undefined);
    assert.equal(p.phase, "failed");
    if (code === 409) assert.equal(calls.at(-2).method, "GET");
    assert.equal(calls.at(-1).method, "DELETE");
  }
});
test("最終回答中、期限と同時に届く判定も開かない", async () => {
  let resolve;
  const { p, time } = setup((method, body) => {
    if (body?.retry) return Response.json(ticket);
    if (method === "PUT") return ok();
    if (body.turn === 5) return new Promise((r) => (resolve = r));
    return ok(
      {
        ...first,
        turn: body.turn + 1,
        clues: first.islands.slice(0, body.turn).map((i) => ({ kind: "animal", mark: i.animal })),
        choices: body.turn === 4 ? [..."ABCDE"] : first.choices,
      },
      body.turn + 1,
    );
  });
  await p.send(prompt);
  p.island.ready();
  for (let i = 0; i < 4; i++) {
    await p.island.choose("animal");
    p.island.applied();
  }
  time(299999);
  const final = { ...p.island.view, choices: [], correct: true };
  const pending = p.island.choose("E");
  time(300000);
  resolve(ok(final, 6));
  await pending;
  assert.equal(p.error, "budget");
  assert.equal(p.island, undefined);
});

test("再開不能なら新しい問題に置き換えない。終了後だけ再依頼できる", async () => {
  const { p, calls } = setup((method, body) =>
    body?.retry ? Response.json(ticket) : method === "PUT" ? ok() : fail(401),
  );
  await p.send(prompt);
  p.island.ready();
  await p.island.choose("animal");
  const n = calls.length;
  await p.retry();
  assert.equal(calls.length, n);
  assert.equal(p.error, "expired");
  p.end();
  await p.send(prompt);
  assert.ok(p.island);
});

test("編集の応答を失ったとき、同じ変更番号で送る。検査不能でも入力を保持", async () => {
  let count = 0;
  const { p, calls } = setup((method, body) => {
    if (body.retry) return Response.json(ticket);
    if (!count++) throw Error();
    return ok();
  });
  await p.send(prompt);
  assert.equal(p.error, "network");
  await p.retry();
  assert.deepEqual(calls[1].body, calls[2].body);
  assert.ok(p.island);
});

test("送信後の中断で遅い予約を破棄", async () => {
  let resolve;
  const { p, calls } = setup(() => new Promise((r) => (resolve = r)));
  const waiting = p.send(prompt);
  p.end();
  resolve(Response.json(ticket));
  await waiting;
  assert.deepEqual(
    calls.map((c) => c.method),
    ["POST", "DELETE"],
  );
  assert.equal(p.island, undefined);
});

test("応答の重複キー、余分な資格、鍵と試行 ID の形式を拒む", async () => {
  for (const raw of [
    JSON.stringify({ ...ticket, key: "x" }),
    JSON.stringify({ ...ticket, token: "x" }),
    JSON.stringify({ ...ticket, attempt: "../" }),
    JSON.stringify(ticket).replace("{", '{"remainingMs":1,'),
  ]) {
    const { p, calls } = setup(() => new Response(raw, { headers: { "Content-Type": "application/json" } }));
    await p.send(prompt);
    assert.equal(p.error, "invalid");
    assert.equal(calls.length, 1);
  }
});

test("表示前の失敗から再接続しても同じ地図だけを開く", async () => {
  const { p, calls, time } = setup((method, body) => (body?.retry ? Response.json(ticket) : ok()));
  await p.send(prompt);
  p.island.fail();
  time(60000);
  await p.retry();
  assert.equal(calls.at(-1).method, "GET");
  assert.equal(p.remaining, 240);
  assert.deepEqual(p.island.view, first);
});

test("古い地図と異なる再接続応答を拒否", async () => {
  const { p } = setup((method, body) =>
    body?.retry ? Response.json(ticket) : method === "GET" ? ok(second, 2) : ok(),
  );
  await p.send(prompt);
  p.island.fail();
  await p.retry();
  assert.equal(p.error, "invalid");
  assert.equal(p.island, undefined);
});

test("タイマーより先に15秒後の応答が届いても同じ操作を再送できる", async () => {
  let now = 0;
  const moves = [];
  const p = new Portal(
    "https://example.org",
    false,
    async (_, init) => {
      const body = JSON.parse(init.body);
      if (body.retry) return Response.json(ticket);
      if (init.method === "PUT") return ok();
      moves.push(init.body);
      now = 15000;
      return ok(second, 2);
    },
    () => now,
    () => {},
    () => false,
    () => {},
    () => crypto.getRandomValues(new Uint8Array(32)),
  );
  await p.send(prompt);
  p.island.ready();
  await p.island.choose("animal");
  assert.equal(p.phase, "resend");
  await p.retry();
  assert.equal(p.phase, "applying");
  assert.equal(moves.length, 2);
  assert.equal(moves[0], moves[1]);
});

async function awaitingPaint(start = 0) {
  let deliver;
  const context = setup((method, body) => {
    if (body?.retry) return Response.json(ticket);
    if (method === "PUT") return ok();
    return new Promise((resolve) => (deliver = resolve));
  });
  const { p, time } = context;
  await p.send(prompt);
  p.island.ready();
  time(start);
  const pending = p.island.choose("animal");
  time(start + 14999);
  deliver(ok(second, 2));
  await pending;
  assert.equal(p.phase, "applying");
  return context;
}

test("14999ms に受理した証拠を15032ms に表示しても進行と通算計測を保つ", async () => {
  const { p, time, records } = await awaitingPaint();
  time(15032);
  assert.equal(p.phase, "applying");
  p.island.applied();
  assert.equal(p.phase, "playing");
  assert.deepEqual(p.island.view, second);
  assert.equal(records.at(-1).ms, 15032);
  assert.equal(p.remaining, 285);
});

test("描画が10秒途絶えたら終了し、古い反映通知では復帰しない", async () => {
  const { p, time, calls } = await awaitingPaint();
  const late = p.island.applied;
  time(24998);
  assert.equal(p.phase, "applying");
  time(24999);
  late();
  assert.equal(p.phase, "failed");
  assert.equal(p.island, undefined);
  assert.equal(calls.at(-1).method, "DELETE");
});

test("描画待ちも最初の送信から300秒で打ち切る", async () => {
  const { p, time } = await awaitingPaint(285000);
  const late = p.island.applied;
  time(300000);
  late();
  assert.equal(p.error, "budget");
  assert.equal(p.island, undefined);
});
