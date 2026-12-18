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
    if (name === "react-native" || name === "react-native-webview")
      return { shortCircuit: true, url: new URL("./native-stub.js", import.meta.url).href };
    if (name === "./session" || name === "./bundle") return next(name + ".ts", context);
    return next(name, context);
  },
  load(url, context, next) {
    if (url.endsWith("/ChestWebView.tsx")) {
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
