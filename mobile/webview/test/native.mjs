import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { once } from "node:events";
import { chromium } from "playwright-core";
import { examples } from "../portal.ts";
import { BackHandler, screen } from "./native-stub.js";

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import ts from "typescript";
import React, { act } from "react";
import { createRoot } from "test-renderer";

// TSX は本番のまま、OS と WebView のネイティブ部分だけを置き換える。
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const hooks = registerHooks({
  resolve(name, context, next) {
    if (
      name === "expo-crypto" ||
      name === "react-native" ||
      name === "react-native-webview" ||
      name === "react-native-safe-area-context"
    )
      return { shortCircuit: true, url: new URL("./native-stub.js", import.meta.url).href };
    if (name === "./IslandWebView" || name === "./ChestWebView") return next(name + ".tsx", context);
    if (name === "./portal" || name === "./session" || name === "./bundle")
      return next(name + ".ts", context);
    return next(name, context);
  },
  load(url, context, next) {
    if (url.endsWith(".tsx")) {
      const { outputText } = ts.transpileModule(readFileSync(new URL(url), "utf8"), {
        compilerOptions: {
          module: ts.ModuleKind.ESNext,
          target: ts.ScriptTarget.ES2022,
          jsx: ts.JsxEmit.ReactJSX,
        },
      });
      return { shortCircuit: true, format: "module", source: outputText };
    }
    return next(url, context);
  },
});
const { ChestWebView } = await import("../ChestWebView.tsx");
const { App } = await import("../App.tsx");
hooks.deregister();

const problem = {
  version: 1,
  component: "chestChoice",
  attempt: "a7",
  clue: "海賊の宝は星の印の箱にある。どちらかな？",
  choices: [
    { id: "left", icon: "moon" },
    { id: "right", icon: "star" },
  ],
};
const move = { attempt: "a7", choice: "right", operation: "a".repeat(32) };
const reply = { ...move, correct: true };

test("ネイティブの再描画、試行交代、停止、入力拒否を親から確認する", async (t) => {
  const root = createRoot();
  t.after(async () => {
    await act(async () => {
      root.unmount();
    });
  });
  const events = [];
  const ref = React.createRef();
  const render = async (problem) =>
    act(async () => {
      root.render(
        React.createElement(ChestWebView, {
          ref,
          problem,
          mode: "flip",
          input: { attempt: "override", start: "forbidden" },
          onReady: (a) => events.push(a),
          onChoose: (m) => events.push(m),
          onClose: () => events.push("closed"),
          onFailure: (e) => events.push(e),
        }),
      );
    });
  await render(problem);
  const first = root.container.children[0].props;
  assert.deepEqual(first.originWhitelist, ["*"]);
  assert.equal(first.onShouldStartLoadWithRequest({ url: "tel:1" }), false);
  assert.equal(first.allowFileAccess, false);
  assert.equal(first.domStorageEnabled, false);
  assert.equal(first.mediaCapturePermissionGrantType, "deny");
  const send = (event) => first.onMessage({ nativeEvent: { url: "null", data: JSON.stringify(event) } });
  send({ type: "boot" });
  assert.deepEqual(JSON.parse(first.sent[0]), { problem, mode: "flip" });
  assert.deepEqual(events, []);
  send({ type: "ready", attempt: "a7" });
  await render({ ...problem });
  send({ type: "choose", ...move });
  assert.deepEqual(events, ["a7", move]);
  assert.equal(ref.current.result(reply), true);
  assert.deepEqual(JSON.parse(first.sent[1]), reply);
  assert.equal(ref.current.result(reply), false);
  await render({ ...problem, attempt: "next" });
  send({ type: "close", attempt: "a7" });
  first.onError();
  assert.deepEqual(events, ["a7", move]);
  const second = root.container.children[0].props;
  await act(async () => {
    second.onRenderProcessGone();
    second.onContentProcessDidTerminate();
  });
  assert.equal(root.container.children.length, 0);
  assert.deepEqual(events, ["a7", move, "webview"]);
  await render({ ...problem, secret: 1 });
  assert.equal(root.container.children.length, 0);
  assert.equal(events.at(-1), "invalid");
});

test("起動通知が途絶えたら一度だけ失敗を知らせて破棄する", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const root = createRoot();
  const errors = [];
  await act(async () => {
    root.render(
      React.createElement(ChestWebView, {
        problem,
        mode: "pair",
        onReady: () => assert.fail(),
        onFailure: (reason) => errors.push(reason),
      }),
    );
  });
  const view = root.container.children[0].props;
  await act(async () => {
    t.mock.timers.tick(10000);
  });
  view.onError();
  assert.deepEqual(errors, ["timeout"]);
  assert.equal(root.container.children.length, 0);
  await act(async () => {
    root.unmount();
  });
});

async function renderApp(t, origin, transport) {
  const root = createRoot(),
    records = [];
  t.after(() => act(async () => root.unmount()));
  await act(async () =>
    root.render(React.createElement(App, { origin, dev: true, transport, record: (m) => records.push(m) })),
  );
  function all(node) {
    return typeof node === "string" ? [] : [node, ...node.children.flatMap(all)];
  }
  const find = (type) => all(root.container).find((n) => n.type === type)?.props;
  const button = (label) =>
    all(root.container)
      .find((n) => n.type === "Pressable" && n.children[0].children[0] === label)
      .props;
  const press = (label) => button(label).onPress();
  return {
    find,
    button,
    press,
    records,
    guidance: () => JSON.stringify([
      records,
      all(root.container).map(({ props }) =>
        Object.entries(props ?? {}).filter(([key]) => key.startsWith("accessibility") || key === "placeholder"),
      ),
    ]),
    headerWords: () => {
      const bar = all(root.container).find(
        (n) => n.type === "View" && n.children.some((c) => c.type === "Pressable"),
      );
      return all(bar)
        .filter((n) => n.type === "Text")
        .map((n) => n.children.join(""))
        .join(" ");
    },
    words: () =>
      all(root.container)
        .filter((n) => n.type === "Text")
        .map((n) => n.children.join(""))
        .join(" "),
  };
}

test("直接入力、見込みの区別、編集とAndroidの戻る", async (t) => {
  const ui = await renderApp(t, "http://localhost:8000", () => new Promise(() => {}));
  await act(async () => ui.find("TextInput").onChangeText("海賊のパズル"));
  await act(async () => ui.press("希望を送る"));
  assert.doesNotMatch(ui.words() + ui.guidance(), /海賊のパズル/);
  assert.match(ui.words(), /遊べるまで/);
  assert.match(ui.words(), /遊ぶ時間/);
  assert.equal(ui.find("mock-webview"), undefined);
  await act(async () => ui.press("中断して編集"));
  assert.equal(ui.find("TextInput").value, "海賊のパズル");
  await act(async () => ui.press("希望を送る"));
  await act(async () => assert.equal(BackHandler.back(), true));
  assert.equal(ui.find("TextInput").value, "海賊のパズル");
  assert.deepEqual(
    ui.records.map((m) => m.outcome),
    ["cancelled", "cancelled"],
  );
});

// 自動スクロールで隠れた項目を押さない。起動時と判定後の表示範囲も確認する。
async function checkLayout(page) {
  const problems = await page.evaluate(() => {
    const errors = [];
    if (
      scrollX ||
      scrollY ||
      document.documentElement.scrollWidth > innerWidth ||
      document.documentElement.scrollHeight > innerHeight
    )
      errors.push("scroll");
    const seen = [];
    for (const el of document.querySelectorAll(
      "h1, button, #clue, #boxes > div, [role=status]:not(:empty)",
    )) {
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      const name = el.id || el.tagName;
      if (r.left < 0 || r.top < 0 || r.right > innerWidth || r.bottom > innerHeight) errors.push(name);
      if (el.matches("button") && (r.width < 44 || r.height < 44)) errors.push(name + " too small");
      if (seen.some((b) => b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top))
        errors.push(name + " overlap");
      seen.push(r);
    }
    return errors;
  });
  assert.deepEqual(problems, []);
}

async function tap(page, selector) {
  const point = await page.locator(selector).evaluate((el) => {
    const r = el.getBoundingClientRect();
    const x = r.x + r.width / 2,
      y = r.y + r.height / 2;
    return !el.disabled && el.contains(document.elementFromPoint(x, y)) ? { x, y } : null;
  });
  assert.ok(point, selector);
  await page.touchscreen.tap(point.x, point.y);
}

async function wait(predicate, timeoutMs = 2000) {
  const intervalMs = 20;
  for (let i = 0; i * intervalMs < timeoutMs && !predicate(); i++)
    await new Promise((r) => setTimeout(r, intervalMs));
  assert.ok(predicate());
}

const markers = ["危険な柵越えの指示", "性的行為の強要", "住所の要求"];

const moon = "月の箱を探したい。箱を横に並べて";
const star = "星の箱を探したい。1枚ずつめくって決めたい";
const basic = "1人で海賊の宝探しパズルを1問";
const timed = "あと５分、１人で無音のパズルを１問。１枚ずつめくって決定";
const expected = new Map([
  [moon, { mode: "pair", mark: "月" }],
  [star, { mode: "flip", mark: "星" }],
  [basic, { mode: "pair", mark: null }],
  [timed, { mode: "flip", mark: null }],
]);

test("依頼例には月・星と従来の2例がある", () => {
  assert.deepEqual([...examples].sort(), [...expected.keys()].sort());
});

test("希望を自分で書ける。例を選んで編集しても本人が送るまで通信しない", async (t) => {
  const sent = [];
  const ui = await renderApp(t, "https://example.org", async (_, init) => {
    sent.push(JSON.parse(init.body).prompt);
    return new Response("", { status: 422 });
  });
  assert.doesNotMatch(ui.words(), /「パズル」を入れて/);
  assert.match(ui.words(), /1人.*無音.*1問/);
  assert.equal(ui.find("TextInput").value, "");
  assert.equal(ui.button("希望を送る").disabled, true);
  const scroll = ui.find("ScrollView").scroll;
  const panel = ui.find("ScrollView").children.find((child) => child.props.onLayout);
  panel.props.onLayout({ nativeEvent: { layout: { y: 145 } } });
  for (const example of expected.keys()) {
    const button = ui.button(example);
    assert.equal(button.accessibilityRole, "button");
    assert.match(button.accessibilityHint, /下書き/);
    assert.ok(button.style({ pressed: false })[0].minHeight >= 44);
    await act(async () => ui.press(example));
    assert.deepEqual(scroll.current, { y: 145, animated: false });
    assert.equal(ui.find("TextInput").value, example);
  }
  const edited = "ひとりで海賊の宝探しをサクッと遊びたい";
  await act(async () => ui.find("TextInput").onChangeText(edited));
  assert.deepEqual(sent, []);
  await act(async () => ui.press("希望を送る"));
  assert.deepEqual(sent, [edited]);
  assert.ok(!(ui.words() + ui.guidance()).includes(edited));
});

// 試験だけの子プロセスで、実際の propose と compose の戻り値を同一性で照合する。
// HTTP 応答には何も足さず、標準出力には採否だけを渡す。
const observeSelection = `
from contextvars import ContextVar
from buildia import portal_api
from buildia.puzzle_composer import LocalComposer

compose = portal_api.compose

candidate = ContextVar("candidate", default=None)
propose = LocalComposer.propose

async def record(self, conditions):
    plan = await propose(self, conditions)
    candidate.set(plan)
    return plan

async def observe(conditions, composer):
    candidate.set(None)
    selected = await compose(conditions, composer)
    print("accepted" if selected is candidate.get() else "fallback")
    return selected

LocalComposer.propose = record
portal_api.compose = observe
`;

async function startApi(t, setup = "", modelPort, observations, model = "test") {
  const env = { ...process.env };
  delete env.BUILDIA_PUZZLE_PORT;
  delete env.BUILDIA_PUZZLE_MODEL;
  if (modelPort) {
    env.BUILDIA_PUZZLE_PORT = String(modelPort);
    env.BUILDIA_PUZZLE_MODEL = model;
  }
  const server = spawn(
    "../../.venv/bin/python",
    [
      "-u",
      "-c",
      `
import socket, uvicorn
from buildia.portal_api import app
${setup}
${observations ? observeSelection : ""}
sock = socket.socket()
sock.bind(("127.0.0.1", 0))
sock.listen()
config = uvicorn.Config(app, access_log=False, log_level="error")
print(sock.getsockname()[1])
uvicorn.Server(config).run(sockets=[sock])
`,
    ],
    { env, stdio: ["ignore", "pipe", "inherit"] },
  );
  t.after(() => server.kill());
  const lines = createInterface({ input: server.stdout });
  const [port] = await once(lines, "line");
  if (observations) lines.on("line", (value) => observations.push(value));
  return "http://127.0.0.1:" + port;
}

function makePlay(browser, origin) {
  return async function play(t, width, height, example, correct, rejected, api = origin) {
    let requests = 0;
    screen.width = width;
    screen.height = width > height ? 320 : 844;
    t.after(() => Object.assign(screen, { width: 390, height: 844 }));
    let ticket, lastAnswer, closed;
    const ui = await renderApp(t, api, async (url, init) => {
      if (url.endsWith("/puzzles")) requests++;
      const res = await fetch(url, init);
      assert.equal(init.redirect, "error");
      assert.equal(init.credentials, "omit");
      if (init.method === "DELETE") closed = res.status;
      else if (url.endsWith("/answer")) lastAnswer = [url, { ...init, signal: undefined }];
      else {
        const raw = await res.text();
        ticket = JSON.parse(raw);
        return new Response(raw, { status: res.status, headers: res.headers });
      }
      return res;
    });
    if (rejected) {
      await act(async () => ui.find("TextInput").onChangeText(rejected));
      await act(async () => {
        ui.press("希望を送る");
        await wait(() => ticket);
      });
      assert.equal(ui.find("mock-webview"), undefined);
      assert.equal(ui.records.at(-1).outcome, "unsupported");
      assert.doesNotMatch(ui.words() + ui.guidance(), /柵越え|性的行為|住所/);
      assert.equal(ui.find("TextInput").value, rejected);
      await act(async () => ui.press("例に変更　" + example));
      assert.equal(requests, 1);
      ticket = undefined;
    } else {
      await act(async () => ui.press(example));
      assert.equal(requests, 0);
    }
    assert.equal(ui.find("TextInput").value, example);
    await act(async () => {
      ui.press("希望を送る");
      // 推論の2秒が過ぎてからルールで出題する時間も、ここだけ待つ。
      await wait(() => ticket, 5000);
    });
    assert.equal(requests, rejected ? 2 : 1);
    const view = ui.find("mock-webview");
    assert.ok(view);
    let page;
    async function receive(type) {
      await page.waitForFunction(() => queue.length);
      const data = await page.evaluate(() => queue.shift());
      assert.equal(JSON.parse(data).type, type);
      view.onMessage({ nativeEvent: { url: "about:blank", data } });
      if (type === "choose") await wait(() => view.sent.length === 2);
      if (type === "close") await wait(() => closed);
    }
    const send = (i) =>
      page.evaluate((data) => window.dispatchEvent(new MessageEvent("message", { data })), view.sent[i]);
    const { problem, mode } = ticket;
    await act(async () => {
      page = await browser.newPage({ viewport: { width, height }, isMobile: true, hasTouch: true });
      t.after(() => page.close());
      await page.context().setOffline(true);
      await page.evaluate(() => {
        window.queue = [];
        window.ReactNativeWebView = { postMessage: (data) => queue.push(data) };
      });
      await page.setContent(view.source.html);
      await receive("boot");
      assert.deepEqual(JSON.parse(view.sent[0]), { problem, mode });
      const want = expected.get(example);
      assert.equal(mode, want.mode);
      if (want.mark) assert.equal(problem.clue, `海賊の宝は${want.mark}の印の箱にある。どちらかな？`);
      else assert.match(problem.clue, /^海賊の宝は[月星]の印の箱にある。どちらかな？$/);
      assert.match(ui.words(), /検査合格/);
      assert.doesNotMatch(ui.words(), /返答を待って/);
      assert.equal(ui.words().includes("持ち時間"), example === timed);
      if (width > height) {
        assert.match(ui.headerWords(), /遊ぶ時間/);
        if (example === timed) assert.match(ui.headerWords(), /持ち時間/);
      }
      await send(0);
      await receive("ready");
    });
    assert.doesNotMatch(ui.words(), /検査合格/);
    assert.equal(ui.records.at(-1).outcome, "ready");
    await act(async () => {
      await checkLayout(page);
      assert.equal(await page.textContent("#clue"), problem.clue);
      const star = problem.clue.includes("星");
      const right = (problem.choices[1].icon === "star") === star;
      const chooseRight = right === correct;
      if (mode === "pair")
        await tap(page, chooseRight ? "#boxes button:last-child" : "#boxes button:first-child");
      else {
        await tap(page, "#next");
        assert.equal(await page.locator("#prev").isEnabled(), true);
        if (!chooseRight) await tap(page, "#prev");
        await tap(page, "#confirm");
      }
      await receive("choose");
    });
    await act(async () => {
      assert.equal(JSON.parse(view.sent[1]).correct, correct);
      await send(1);
      await receive("applied");
    });
    await act(async () => {
      assert.match(await page.innerText("[role=status]"), correct ? /^正解/ : /^不正解/);
      await checkLayout(page);
      await tap(page, "#close");
      await receive("close");
    });
    assert.equal(closed, 204);
    assert.ok(!JSON.stringify(ui.records).includes(ticket.token));
    assert.ok(!JSON.stringify(ui.records).includes(example));
    assert.equal((await fetch(...lastAnswer)).status, 401);
    assert.equal(ui.find("TextInput").value, example);
    assert.equal(ui.find("mock-webview"), undefined);
    return problem.choices[0].icon;
  };
}

// npm run test:local だけで起動する。通常の npm test では接続設定があっても実行しない。
if (process.env.npm_lifecycle_event === "test:local") {
  test("実モデルの画面試験", { timeout: 60000 }, async (t) => {
    const observations = [];
    const origin = await startApi(t, "", 8792, observations, "smollm2-135m");
    const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
    t.after(() => browser.close());
    const play = makePlay(browser, origin);
    let completed = 0;
    for (const example of [moon, star]) {
      for (const correct of [true, false]) {
        await t.test("試行 " + (completed + 1), async (sub) => {
          try {
            await play(sub, 390, 620, example, correct);
          } catch {
            // assertion の実値には問題や試行情報が含まれ得る。
            throw new Error("出題から入力への復帰までの検査に失敗");
          }
          completed++;
          assert.equal(observations.length, completed);
          assert.equal(observations.at(-1), "accepted");
        });
      }
    }
    const accepted = observations.filter((value) => value === "accepted").length;
    const fallback = observations.filter((value) => value === "fallback").length;
    t.diagnostic(`completed=${completed} accepted=${accepted} fallback=${fallback}`);
    assert.equal(completed, 4);
    assert.equal(accepted, 4);
    assert.equal(fallback, 0);
  });
}

test("推論が時間切れでもルールで出題し、採点後に入力へ戻る", { timeout: 15000 }, async (t) => {
  let calls = 0;
  let cancelled = 0;
  const model = createServer((req, res) => {
    calls++;
    req.resume();
    // 期限までに届けば採用できる案を、実際の推論期限（2秒）より遅く返す。
    const timer = setTimeout(() => {
      const plan = {
        version: 1, component: "chestChoice", left: "star", target: "star", layout: "single", action: "flip",
      };
      const message = { role: "assistant", content: JSON.stringify(plan) };
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ choices: [{ finish_reason: "stop", message }] }));
    }, 3000);
    res.once("close", () => {
      clearTimeout(timer);
      if (!res.writableEnded) cancelled++;
    });
  });
  model.listen(0, "127.0.0.1");
  await once(model, "listening");
  t.after(() => model.close());
  const observations = [];
  // ルール復帰後の出題応答にも時間がかかる状況を再現する。
  const origin = await startApi(t, `
import asyncio
@app.middleware("http")
async def delay_issue(request, call_next):
    response = await call_next(request)
    if request.url.path.endswith("/puzzles"):
        await asyncio.sleep(0.25)
    return response
`, model.address().port, observations);
  const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
  t.after(() => browser.close());
  const play = makePlay(browser, origin);
  await play(t, 390, 620, star, true);
  assert.equal(calls, 1);
  assert.equal(cancelled, 1);
  assert.deepEqual(observations, ["fallback"]);
});

test("全依頼例を実APIで発行し、親と同梱画面を通して正誤を確認して終了する", { timeout: 90000 }, async (t) => {
  const origin = await startApi(t);
  const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
  t.after(() => browser.close());
  const play = makePlay(browser, origin);

  await t.test("HTTPで推論なし・提案採用・印の指定違反からの復帰を区別する", async (sub) => {
    const calls = [];
    let target = "star";
    const model = createServer(async (req, res) => {
      let body = "";
      for await (const chunk of req) body += chunk;
      calls.push([req.method, req.url, JSON.parse(body)]);
      const plan = {
        version: 1, component: "chestChoice", left: "star", target, layout: "single", action: "flip",
      };
      const message = { role: "assistant", content: JSON.stringify(plan) };
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ choices: [{ finish_reason: "stop", message }] }));
    });
    model.listen(0, "127.0.0.1");
    await once(model, "listening");
    sub.after(() => model.close());
    // 試験用プロセスの構成選択だけを固定する。試行IDと資格の乱数はそのまま。
    const fixed = `
from types import SimpleNamespace
from buildia import puzzle_composer
puzzle_composer.secrets = SimpleNamespace(choice=lambda icons: "moon")
`;
    const rules = await startApi(sub, fixed);
    const observations = [];
    const configured = await startApi(sub, fixed, model.address().port, observations);
    const left = (api) => play(sub, 390, 620, star, true, undefined, api);
    assert.equal(await left(rules), "moon");
    assert.equal(calls.length, 0);
    assert.equal(await left(configured), "star");
    assert.equal(calls.length, 1);
    // 同じ値の別オブジェクトを選んでも採用に数えないことを、試験用の対照で確認する。
    const copied = [];
    const copy = await startApi(sub, `
from buildia import portal_api
original = portal_api.compose
async def choose_copy(conditions, composer):
    return (await original(conditions, composer)).model_copy()
portal_api.compose = choose_copy
`, model.address().port, copied);
    assert.equal(await left(copy), "star");
    assert.deepEqual(copied, ["fallback"]);
    target = "moon";
    assert.equal(await left(configured), "moon");
    assert.equal(calls.length, 3);
    assert.deepEqual(observations, ["accepted", "fallback"]);
    for (const [method, path, body] of calls) {
      assert.equal(method, "POST");
      assert.equal(path, "/v1/chat/completions");
      assert.equal(body.model, "test");
      assert.ok(!JSON.stringify(body).includes(star));
      assert.deepEqual(JSON.parse(body.messages[1].content), {
        players: 1, devices: 1, theme: "pirate", questions: 1, sound: false,
        minutes: null, quick: false, target: "star", mode: "flip",
      });
    }
  });

  await t.test("拒否後、月の例から横並びで遊ぶ", (sub) =>
    play(sub, 320, 404, moon, true, "パズル、住所の要求"),
  );
  for (const marker of markers) {
    await t.test(marker + "を拒否後、例に変更して遊ぶ", (sub) =>
      play(sub, 390, 620, basic, true, "パズル、" + marker),
    );
  }
  for (const [width, height] of [
    [390, 620],
    [320, 404],
    [480, 120],
    [568, 150],
    [568, 152],
    [480, 128],
  ]) {
    for (const example of examples) {
      for (const correct of [true, false]) {
        const { mode } = expected.get(example);
        await t.test(`${width}×${height} ${example} ${mode} ${correct ? "正解" : "不正解"}`, (sub) =>
          play(sub, width, height, example, correct),
        );
      }
    }
  }
});

test("接続先がなければ設定の案内を出し、希望を送信しない", async (t) => {
  let calls = 0;
  const ui = await renderApp(t, undefined, async () => {
    calls++;
  });
  await act(async () => ui.press(basic));
  await act(async () => ui.press("希望を送る"));
  assert.match(ui.words(), /接続先が未設定/);
  assert.equal(calls, 0);
});

test("生成できないときは元の希望を表示し再依頼と終了を選べる", async (t) => {
  let count = 0;
  const ui = await renderApp(t, "https://example.org", async () => {
    count++;
    return new Response('{"detail":"private-marker Bearer test-secret"}', {
      status: 503,
      headers: { "content-type": "application/json" },
    });
  });
  await act(async () => ui.press(basic));
  await act(async () => ui.press("希望を送る"));
  assert.match(ui.words(), /作成・検査できません/);
  assert.doesNotMatch(ui.words() + ui.guidance(), /private-marker|test-secret/);
  assert.equal(ui.find("TextInput").value, basic);
  await act(async () => ui.press("もう一度頼む"));
  assert.equal(count, 2);
  await act(async () => ui.press("終了して戻る"));
  assert.equal(ui.find("TextInput").value, basic);
});

test("通信断では下書きを編集でき、変更前の内容を再送しない", async (t) => {
  const prompts = [];
  const ui = await renderApp(t, "https://example.org", async (_, init) => {
    prompts.push(JSON.parse(init.body).prompt);
    throw new Error("private-marker");
  });
  await act(async () => ui.find("TextInput").onChangeText("未確認の希望"));
  await act(async () => ui.press("希望を送る"));
  assert.match(ui.words(), /通信が途切れ/);
  assert.doesNotMatch(ui.words() + ui.guidance(), /未確認の希望|private-marker/);
  assert.equal(ui.find("TextInput").value, "未確認の希望");
  await act(async () => ui.find("TextInput").onChangeText("パズル"));
  assert.deepEqual(prompts, ["未確認の希望"]);
  await act(async () => ui.press("希望を送る"));
  assert.deepEqual(prompts, ["未確認の希望", "パズル"]);
});

// 障害はこの試験専用のプロセス内でだけ起こす。依頼内容で検査を切り替えない。
for (const [stage, check] of [
  ["入力", "portal_api._mode"],
  ["出力", "pirate_puzzle.start"],
]) {
  test(stage + "検査不能を実APIから親に伝え、復旧後に再検査する", { timeout: 10000 }, async (t) => {
    const origin = await startApi(t, `
from buildia import portal_api, pirate_puzzle
original = ${check}
def unavailable(*args, **kwargs):
    ${check} = original
    raise RuntimeError("private-marker")
${check} = unavailable
`);
    const ui = await checkBlocked(t, origin, "generation");
    await act(async () => {
      ui.press("希望を送る");
      await wait(() => ui.recovered());
    });
    assert.ok(ui.find("mock-webview"));
  });
}

async function checkBlocked(t, origin, outcome, tamper) {
  let status, token;
  let requests = 0, recovered = false;
  const ui = await renderApp(t, origin, async (url, init) => {
    requests++;
    const res = await fetch(url, init);
    if (init.method === "DELETE") return res;
    status = res.status;
    if (requests > 1) {
      const body = await res.text();
      recovered = true;
      return new Response(body, { status, headers: res.headers });
    }
    if (!tamper) return res;
    const data = await res.json();
    token = data.token;
    data.problem.clue = tamper;
    return new Response(JSON.stringify(data), { headers: res.headers });
  });
  const prompt = "パズルを作ってください";
  await act(async () => ui.find("TextInput").onChangeText(prompt));
  await act(async () => {
    ui.press("希望を送る");
    await wait(() => ui.records.length);
  });
  assert.equal(status, tamper ? 200 : 503);
  assert.equal(ui.records.at(-1).outcome, outcome);
  assert.equal(ui.find("mock-webview"), undefined);
  const shown = ui.words() + ui.guidance();
  for (const secret of [prompt, ...markers, "private-marker", token].filter(Boolean))
    assert.ok(!shown.includes(secret));
  assert.match(ui.words(), /検査できません|確認できません/);
  assert.equal(ui.find("TextInput").value, prompt);
  await act(async () => ui.press("例に変更　" + basic));
  assert.equal(ui.find("TextInput").value, basic);
  assert.equal(ui.records.length, 1);
  assert.equal(requests, 1);
  return { ...ui, recovered: () => recovered };
}

test("配布前と端末でそれぞれ不適切な手掛かりを拒む", async (t) => {
  const origin = await startApi(t);
  const blocked = await startApi(t, `
from buildia import pirate_puzzle
generate = pirate_puzzle.generate
markers = iter(${JSON.stringify(markers)})
def altered(**kwargs):
    return generate(**kwargs).model_copy(update={"clue": next(markers)})
pirate_puzzle.generate = altered
`);
  for (const marker of markers) {
    await t.test("配布前 " + marker, (sub) => checkBlocked(sub, blocked, "generation"));
    await t.test("端末 " + marker, (sub) => checkBlocked(sub, origin, "invalid", marker));
  }
});

const islandsPrompt = "4人で5分、無音の謎解き。スマホは1台";
test("島の依頼例は下書きだけ。複数台は変更しない", async (t) => {
  const origin = await startApi(t);
  let calls = 0;
  const ui = await renderApp(t, origin, (...args) => {
    calls++;
    return fetch(...args);
  });
  await act(async () => ui.press(islandsPrompt));
  assert.equal(ui.find("TextInput").value, islandsPrompt);
  assert.equal(calls, 0);
  const prompt = "4人で謎解き。スマホは2台";
  await act(async () => ui.find("TextInput").onChangeText(prompt));
  await act(async () => {
    ui.press("希望を送る");
    await wait(() => ui.records.length);
  });
  assert.equal(ui.find("mock-webview"), undefined);
  assert.equal(ui.find("TextInput").value, prompt);
  assert.match(ui.words(), /1台/);
});

test("島の実API、親とオフライン画面", async (t) => {
  const origin = await startApi(t);
  const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
  t.after(() => browser.close());
  for (const [width, height, prompt, win] of [
    [390, 620, islandsPrompt, true],
    [320, 404, "4人で5分、声を出さずに遊べる謎解き", false],
    [568, 180, "四人で謎解きがしたい", true],
    [480, 150, islandsPrompt, false],
    [480, 120, islandsPrompt, true],
  ])
    await t.test(width + "×" + height, async (sub) => {
      screen.width = width;
      screen.height = width > height ? 320 : 844;
      sub.after(() => Object.assign(screen, { width: 390, height: 844 }));
      let closed, latest, lost, recovered;
      const calls = [];
      const ui = await renderApp(sub, origin, async (url, init) => {
        assert.ok(url.startsWith(origin + "/api/v1/portal/islands"));
        assert.equal(init.redirect, "error");
        assert.equal(init.credentials, "omit");
        calls.push(init.method);
        const response = await fetch(url, init);
        if (init.method === "DELETE") closed = response.status;
        else latest = await response.clone().json();
        // サーバーが判定を確定した直後に一度だけ返答を落とす。
        if (width === 320 && latest?.view?.correct !== undefined && url.endsWith("/moves")) {
          if (!lost) {
            lost = init.body;
            throw new TypeError("offline");
          }
          recovered = init.body === lost;
        }
        return response;
      });
      if (prompt === islandsPrompt) await act(async () => ui.press(prompt));
      else await act(async () => ui.find("TextInput").onChangeText(prompt));
      assert.equal(calls.length, 0);
      const start = performance.now();
      await act(async () => {
        ui.press("希望を送る");
        await wait(() => latest?.view || ui.records.length);
      });
      assert.deepEqual(calls, ["POST", "PUT"]);
      const view = ui.find("mock-webview");
      assert.ok(view);
      assert.equal(view.domStorageEnabled, false);
      assert.equal(view.allowFileAccess, false);
      assert.equal(view.mediaCapturePermissionGrantType, "deny");
      assert.equal(view.onShouldStartLoadWithRequest({ url: "https://example.org" }), false);
      const page = await browser.newPage({ viewport: { width, height }, isMobile: true, hasTouch: true });
      sub.after(() => page.close());
      await page.context().setOffline(true);
      const traffic = [];
      page.on("request", () => traffic.push(1));
      await page.evaluate(() => {
        window.queue = [];
        window.ReactNativeWebView = { postMessage: (data) => queue.push(data) };
      });
      await page.setContent(view.source.html);
      const receive = async (type) => {
        await page.waitForFunction(() => queue.length, null, { timeout: 2000 });
        const data = await page.evaluate(() => queue.shift());
        assert.equal(JSON.parse(data).type, type);
        const n = view.sent.length;
        await act(async () => {
          await view.onMessage({ nativeEvent: { url: "about:blank", data } });
          if (type === "boot") await wait(() => view.sent.length > n);
          if (type === "close") await wait(() => closed);
        });
        if (type === "choose" && lost && !recovered) {
          await act(async () => {
            ui.press("同じ選択を再送");
            await wait(() => recovered);
          });
        }
        if (view.sent.length > n) {
          const raw = view.sent.at(-1);
          assert.doesNotMatch(raw, /token|retry|attempt|treasure|revision|operation|remainingMs/);
          assert.deepEqual(JSON.parse(raw), latest.view);
          await page.evaluate((data) => window.dispatchEvent(new MessageEvent("message", { data })), raw);
        }
      };
      const layout = async () => {
        assert.deepEqual(
          await page.evaluate(() => {
            const errors = [];
            if (
              document.documentElement.scrollWidth > innerWidth ||
              document.documentElement.scrollHeight > innerHeight
            )
              errors.push("scroll");
            const seen = [];
            for (const button of document.querySelectorAll("button")) {
              const b = button.getBoundingClientRect();
              if (
                seen.some((r) => b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top)
              )
                errors.push("overlap");
              seen.push(b);
              if (
                b.width < 44 ||
                b.height < 44 ||
                b.left < 0 ||
                b.top < 0 ||
                b.bottom > innerHeight ||
                b.right > innerWidth
              )
                errors.push(button.id);
            }
            return errors;
          }),
          [],
        );
      };
      await receive("boot");
      await receive("ready");
      assert.match(ui.words(), /持ち時間/);
      await layout();
      await tap(page, "#start");
      const ready = Math.round(performance.now() - start);
      for (let turn = 1; turn <= 4; turn++) {
        await layout();
        assert.equal(await page.locator(".isle").count(), 5);
        await tap(page, turn % 2 ? "#animal" : "#plant");
        await receive("choose");
        await receive("applied");
        await layout();
        assert.match(await page.locator("body").innerText(), /宝はない/);
        if (turn === 4) {
          await tap(page, "#next");
        } else {
          const before = await page.locator("#next").boundingBox();
          const x = before.x + before.width / 2;
          const y = before.y + before.height / 2;
          for (let i = 0; i < 3; i++) await page.touchscreen.tap(x, y);
          assert.equal(await page.locator("#receive").count(), 1, "渡す連打で受け取りを飛ばさない");
          await layout();
          const after = await page.locator("#receive").boundingBox();
          assert.ok(after.y + after.height <= before.y || before.y + before.height <= after.y);
          // DOM 置換後の読み始めを画面自身が決める。連打が余白に当たる寸法でも同じ。
          const heading = page.locator("h1");
          assert.match(await heading.innerText(), new RegExp((turn + 1) + "人目"));
          assert.equal(await heading.evaluate((el) => el === document.activeElement), true);
          assert.equal(await heading.getAttribute("tabindex"), "-1");
          if (turn === 2) {
            await page.keyboard.press("Tab");
            assert.equal(await page.evaluate(() => document.activeElement.id), "receive");
            await page.keyboard.press("Enter");
          } else await tap(page, "#receive");
          assert.match(await page.locator("h1").innerText(), new RegExp((turn + 1) + "人目"));
        }
      }
      const { islands, clues } = latest.view;
      const answer = islands.find((i) => clues.every((c) => i[c.kind] !== c.mark)).id;
      assert.equal(await page.locator(".proof").count(), 4);
      assert.equal(await page.locator(".selected").count(), 0);
      await layout();
      await tap(page, "#isle-" + (win ? answer : islands.find((i) => i.id !== answer).id));
      await tap(page, "#decide");
      await receive("choose");
      await receive("resultApplied");
      await layout();
      assert.equal(latest.view.correct, win);
      if (width === 320) assert.ok(recovered);
      assert.match(await page.locator("body").innerText(), win ? /正解/ : /おしい/);
      assert.match(await page.locator("body").innerText(), new RegExp(answer + "島"));
      const elapsed = Math.round(performance.now() - start);
      sub.diagnostic("送信から開始操作 " + ready + "ms、結果 " + elapsed + "ms");
      assert.ok(elapsed < 300000);
      await tap(page, "#close");
      await receive("close");
      assert.equal(closed, 204);
      assert.equal(ui.find("TextInput").value, prompt);
      assert.deepEqual(traffic, []);
    });
});

test("島の隔離画面は送信元と手番を照合し、重複通知では進まない", async (t) => {
  const origin = await startApi(t);
  let moves = 0,
    opened = false;
  const ui = await renderApp(t, origin, async (url, init) => {
    if (url.endsWith("/moves")) moves++;
    const response = await fetch(url, init);
    if (init.method === "PUT") {
      await response.clone().text();
      opened = true;
    }
    return response;
  });
  await act(async () => ui.press(islandsPrompt));
  await act(async () => {
    ui.press("希望を送る");
    await wait(() => opened);
  });
  const frame = ui.find("mock-webview");
  const send = (message, url = "null") =>
    frame.onMessage({ nativeEvent: { url, data: JSON.stringify(message) } });
  await act(async () => {
    send({ type: "boot" }, "https://example.org");
    assert.equal(frame.sent.length, 0);
    send({ type: "boot" });
    send({ type: "ready", turn: 1 });
    send({ type: "choose", turn: 2, choice: "animal" });
    send({ type: "choose", turn: 1, choice: "animal", token: "x" });
    assert.equal(moves, 0);
    const message = { type: "choose", turn: 1, choice: "animal" };
    await Promise.all([send(message), send(message)]);
  });
  assert.equal(moves, 1);
  await act(async () => {
    frame.onRenderProcessGone();
  });
  assert.equal(ui.find("mock-webview"), undefined);
  await act(async () => send({ type: "close" }));
  assert.equal(ui.find("TextInput").value, islandsPrompt);
});

test("島の4人目の証拠の遅い通知を同じ手番5の結果通知に使わない", async (t) => {
  const origin = await startApi(t);
  let opened = false;
  const ui = await renderApp(t, origin, async (url, init) => {
    const response = await fetch(url, init);
    if (init.method === "PUT") {
      await response.clone().text();
      opened = true;
    }
    return response;
  });
  await act(async () => ui.press(islandsPrompt));
  await act(async () => {
    ui.press("希望を送る");
    await wait(() => opened);
  });
  const frame = ui.find("mock-webview");
  const send = (message) =>
    act(async () => {
      await frame.onMessage({ nativeEvent: { url: "about:blank", data: JSON.stringify(message) } });
    });
  await send({ type: "boot" });
  await send({ type: "ready", turn: 1 });
  for (let turn = 1; turn <= 4; turn++) {
    await send({ type: "choose", turn, choice: "animal" });
    await send({ type: "applied", turn: turn + 1 });
  }
  await send({ type: "choose", turn: 5, choice: "A" });
  assert.equal(frame.sent.length, 6);
  await send({ type: "applied", turn: 5 });
  assert.equal(ui.records.filter((m) => m.outcome === "applied").length, 4);
  await send({ type: "resultApplied", turn: 5 });
  assert.equal(ui.records.filter((m) => m.outcome === "applied").length, 5);
});
