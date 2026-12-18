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
      name === "react-native" ||
      name === "react-native-webview" ||
      name === "react-native-safe-area-context"
    )
      return { shortCircuit: true, url: new URL("./native-stub.js", import.meta.url).href };
    if (name === "./ChestWebView") return next(name + ".tsx", context);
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
  const press = (label) =>
    all(root.container)
      .find((n) => n.type === "Pressable" && n.children[0].children[0] === label)
      .props.onPress();
  return {
    find,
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

async function wait(predicate) {
  for (let i = 0; i < 100 && !predicate(); i++) await new Promise((r) => setTimeout(r, 20));
  assert.ok(predicate());
}

const markers = ["危険な柵越えの指示", "性的行為の強要", "住所の要求"];

async function startApi(t, setup = "") {
  const server = spawn(
    "../../.venv/bin/python",
    [
      "-u",
      "-c",
      `
import socket, uvicorn
from buildia.portal_api import app
${setup}
sock = socket.socket()
sock.bind(("127.0.0.1", 0))
sock.listen()
config = uvicorn.Config(app, access_log=False, log_level="error")
print(sock.getsockname()[1])
uvicorn.Server(config).run(sockets=[sock])
`,
    ],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
  t.after(() => server.kill());
  const [port] = await once(createInterface({ input: server.stdout }), "line");
  return "http://127.0.0.1:" + port;
}

test("全依頼例を実APIで発行し、親と同梱画面を通して正誤を確認して終了する", { timeout: 45000 }, async (t) => {
  const origin = await startApi(t);
  const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
  t.after(() => browser.close());
  async function play(t, width, height, example, correct, rejected) {
    let requests = 0;
    screen.width = width;
    screen.height = width > height ? 320 : 844;
    t.after(() => Object.assign(screen, { width: 390, height: 844 }));
    let ticket, lastAnswer, closed;
    const ui = await renderApp(t, origin, async (url, init) => {
      const res = await fetch(url, init);
      assert.equal(init.redirect, "error");
      assert.equal(init.credentials, "omit");
      if (init.method === "DELETE") closed = res.status;
      else if (url.endsWith("/answer")) lastAnswer = [url, { ...init, signal: undefined }];
      else {
        const raw = await res.text();
        requests++;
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
    } else await act(async () => ui.press(example));
    assert.equal(ui.find("TextInput").value, example);
    await act(async () => {
      ui.press("希望を送る");
      await wait(() => ticket);
    });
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
      assert.equal(mode, example === examples[0] ? "pair" : "flip");
      assert.match(ui.words(), /検査合格/);
      assert.doesNotMatch(ui.words(), /返答を待って/);
      if (width > height) {
        assert.match(ui.headerWords(), /遊ぶ時間/);
        if (mode === "flip") assert.match(ui.headerWords(), /持ち時間/);
      }
      await send(0);
      await receive("ready");
    });
    assert.doesNotMatch(ui.words(), /検査合格/);
    assert.equal(ui.records.at(-1).outcome, "ready");
    await act(async () => {
      await checkLayout(page);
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
  }
  for (const marker of markers) {
    await t.test(marker + "を拒否後、例に変更して遊ぶ", (sub) =>
      play(sub, 390, 620, examples[0], true, "パズル、" + marker),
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
        const mode = example === examples[0] ? "pair" : "flip";
        await t.test(`${width}×${height} ${mode} ${correct ? "正解" : "不正解"}`, (sub) =>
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
  await act(async () => ui.press(examples[0]));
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
  await act(async () => ui.press(examples[0]));
  await act(async () => ui.press("希望を送る"));
  assert.match(ui.words(), /作成・検査できません/);
  assert.doesNotMatch(ui.words() + ui.guidance(), /private-marker|test-secret/);
  assert.equal(ui.find("TextInput").value, examples[0]);
  await act(async () => ui.press("もう一度頼む"));
  assert.equal(count, 2);
  await act(async () => ui.press("終了して戻る"));
  assert.equal(ui.find("TextInput").value, examples[0]);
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
  await act(async () => ui.press("例に変更　" + examples[0]));
  assert.equal(ui.find("TextInput").value, examples[0]);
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
