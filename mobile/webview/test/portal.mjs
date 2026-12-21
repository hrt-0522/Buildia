import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

test("ネイティブ起動と両OSの書き出しを同じ入口で行う", () => {
  const pkg = JSON.parse(readFileSync("package.json"));
  assert.match(pkg.scripts.start ?? "", /expo start/);
  assert.match(pkg.scripts.export ?? "", /expo export/);
  assert.match(readFileSync(pkg.main, "utf8"), /registerRootComponent/);
});

const problem = {
  version: 1,
  component: "chestChoice",
  attempt: "a".repeat(24),
  clue: "海賊の宝は星の印の箱にある。どちらかな？",
  choices: [
    { id: "left", icon: "moon" },
    { id: "right", icon: "star" },
  ],
};
const issued = { problem, mode: "pair", token: "b".repeat(42) + "A" };
const move = { attempt: problem.attempt, operation: "c".repeat(32), choice: "left" };
const body = JSON.stringify(issued);
const origin = "https://example.org";
const ok = (data = body) => new Response(data, { headers: { "Content-Type": "application/json" } });
async function setup(fetcher, url = origin) {
  const { Portal } = await import("../portal.ts");
  const records = [],
    results = [];
  let now = 0;
  const p = new Portal(
    url,
    false,
    fetcher,
    () => now,
    () => {},
    (r) => !!results.push(r),
    (r) => records.push(r),
  );
  return {
    p,
    records,
    results,
    time: (n) => {
      now = n;
      p.tick();
    },
  };
}

test("操作可能まで測る。60秒ちょうどで遅着を拒み、編集・再送で総枠を戻さない", async () => {
  const { p, time, records } = await setup(async () => ok());
  await p.send("あと 五 分、パズル");
  const old = p.game;
  assert.equal(p.phase, "loading");
  assert.deepEqual(records, []);
  time(60000);
  assert.equal(p.error, "timeout");
  assert.equal(p.remaining, 240);
  await p.retry();
  old.onReady(problem.attempt);
  assert.equal(p.phase, "loading");
  time(61000);
  p.game.onReady(problem.attempt);
  assert.equal(p.phase, "playing");
  assert.deepEqual(
    records.map((r) => [r.outcome, r.ms]),
    [
      ["timeout", 60000],
      ["ready", 1000],
    ],
  );
  assert.ok(!JSON.stringify(records).includes("パズル"));
  p.edit();
  await p.send("パズル");
  time(300000);
  assert.equal(p.error, "budget");
  assert.equal(p.game, undefined);
});

test("送信連打と中断後の合格を無視して回収する", async () => {
  const pending = Promise.withResolvers(),
    calls = [];
  const { p, records } = await setup(async (_, init) => {
    calls.push(init.method);
    return init.method === "DELETE" ? new Response(null, { status: 204 }) : pending.promise;
  });
  const first = p.send("パズル");
  p.send("無音のパズル");
  p.end();
  pending.resolve(ok());
  await first;
  assert.deepEqual(calls, ["POST", "DELETE"]);
  assert.equal(p.phase, "input");
  assert.equal(records[0].outcome, "cancelled");
});

test("設定不備なら送信しない", async () => {
  for (const url of [
    "",
    "http://localhost",
    "https://127.0.0.1",
    "https://x@host.com",
    "https://host.com/a",
    "https://host.com?x",
    "https://127.1",
  ]) {
    let calls = 0;
    const { p } = await setup(async () => {
      calls++;
      return ok();
    }, url);
    await p.send("パズル");
    assert.equal(calls, 0);
    assert.equal(p.error, "config");
  }
});

test("重複・非整数表記・秘密の混入・不正な型を開かない", async () => {
  for (const data of [
    body.replace('"version":1', '"version":2,"version":1'),
    body.replace(":1,", ":1.0,"),
    body.replace(":1,", ":1e0,"),
    body.replace('"pair"', "true"),
    body.replace('"moon"', '"star"'),
    body.replace('{"problem"', '{"answer":1,"problem"'),
    body.replace(issued.token, "bad"),
  ]) {
    const { p } = await setup(async () => ok(data));
    await p.send("パズル");
    assert.equal(p.error, "invalid");
    assert.equal(p.game, undefined);
  }
});

test("回答通信断後は同じ選択とIDだけを再送し、照合済みの判定を一度だけ返す", async () => {
  const requests = [];
  const { p, results } = await setup(async (url, init) => {
    if (!url.endsWith("/answer")) return ok();
    requests.push(init);
    if (requests.length === 1) throw Error();
    return ok(JSON.stringify({ ...move, correct: false }));
  });
  await p.send("パズル");
  p.game.onReady(problem.attempt);
  await Promise.all([p.game.onChoose(move), p.game.onChoose(move)]);
  assert.equal(p.error, "network");
  await p.retry();
  assert.equal(requests.length, 2);
  assert.equal(requests[0].body, requests[1].body);
  assert.deepEqual(results, [{ ...move, correct: false }]);
  p.game.onClose(move.attempt);
  assert.equal(p.phase, "input");
});

test("失敗の種類と再依頼、60秒後に届いた旧応答を区別する", async () => {
  for (const [status, reason] of [
    [422, "unsupported"],
    [503, "generation"],
    [0, "network"],
  ]) {
    const { p, records } = await setup(async () => {
      if (!status) throw Error("秘密");
      return new Response('{"detail":"生成失敗"}', {
        status,
        headers: { "content-type": "application/json" },
      });
    });
    await p.send("パズル");
    assert.equal(p.error, reason);
    assert.equal(p.prompt, "パズル");
    assert.equal(records[0].outcome, reason);
    p.end();
    assert.equal(p.phase, "input");
  }
  const pending = Promise.withResolvers();
  let count = 0;
  const { p, time, records } = await setup(async () => (++count === 1 ? pending.promise : ok()));
  const late = p.send("パズル");
  time(60000);
  await p.retry();
  const game = p.game;
  pending.resolve(ok(body.replace(problem.attempt, "z".repeat(24))));
  await late;
  assert.equal(p.game, game);
  game.onReady(move.attempt);
  assert.equal(records[1].retry, true);
});

test("判定に含まれる試行・操作・選択・型をすべて照合する", async () => {
  for (const change of [
    { attempt: "a" },
    { operation: "b" },
    { choice: "right" },
    { correct: 1 },
    { token: "x" },
  ]) {
    const { p, results } = await setup(async (url) =>
      url.endsWith("/answer") ? ok(JSON.stringify({ ...move, correct: true, ...change })) : ok(),
    );
    await p.send("パズル");
    p.game.onReady(move.attempt);
    await p.game.onChoose(move);
    assert.equal(p.error, "invalid");
    assert.deepEqual(results, []);
  }
});

test("回答時間切れからの再送中、遅れて届く初回の判定を捨てる", async () => {
  const late = Promise.withResolvers();
  let answers = 0;
  const { p, time, results, records } = await setup(async (url) =>
    url.endsWith("/answer")
      ? ++answers === 1
        ? late.promise
        : ok(JSON.stringify({ ...move, correct: true }))
      : ok(),
  );
  await p.send("パズル");
  p.game.onReady(move.attempt);
  const first = p.game.onChoose(move);
  time(15000);
  assert.equal(p.phase, "resend");
  await p.retry();
  late.resolve(ok(JSON.stringify({ ...move, correct: false })));
  await first;
  p.game.onApplied();
  assert.deepEqual(results, [{ ...move, correct: true }]);
  assert.deepEqual(
    records.map((m) => m.outcome),
    ["ready", "timeout", "applied"],
  );
  assert.equal(records[2].retry, true);
});

test("配布版の互換表どおりに React とネイティブ依存を一つずつ解決する", () => {
  const { packages } = JSON.parse(readFileSync("package-lock.json"));
  const versions = JSON.parse(readFileSync("node_modules/expo/bundledNativeModules.json"));
  for (const name of ["react", "expo-crypto", "react-native", "react-native-webview", "react-native-safe-area-context"]) {
    assert.deepEqual(
      Object.keys(packages).filter((path) => path.endsWith("node_modules/" + name)),
      ["node_modules/" + name],
    );
    assert.equal(packages["node_modules/" + name].version, versions[name].replace(/^~/, ""));
  }
});
