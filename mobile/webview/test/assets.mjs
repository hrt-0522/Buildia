import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chromium } from "playwright-core";
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), "chest-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const cwd = join(root, "webview");
  cpSync("../chest", join(root, "chest"), { recursive: true });
  for (const file of ["bundle.mjs", "bridge.js"]) cpSync(file, join(cwd, file));
  return {
    edit(file, change) {
      const path = join(root, "chest", file);
      const original = readFileSync(path, "utf8");
      const edited = change(original);
      assert.notEqual(edited, original);
      writeFileSync(path, edited);
    },
    build(ok) {
      const result = spawnSync(process.execPath, ["bundle.mjs"], { cwd, encoding: "utf8" });
      assert.equal(result.status, ok ? 0 : 1, result.stderr);
      const output = join(cwd, "bundle.ts");
      assert.equal(existsSync(output), ok);
      if (ok) return JSON.parse(readFileSync(output, "utf8").replace(/^export const html: string = |;\n$/g, ""));
    },
    root,
    island: join(root, "chest/island.svg"),
    ledger: join(root, "chest/assets.json"),
  };
}

test("別の場所から起動しても呼び出し元の同名ファイルを変更しない", (t) => {
  const files = fixture(t);
  const dummy = join(files.root, "bundle.ts");
  const output = join(files.root, "webview/bundle.ts");
  writeFileSync(dummy, "呼び出し元のダミー");
  function run() {
    const result = spawnSync(process.execPath, ["webview/bundle.mjs"], {
      cwd: files.root,
      encoding: "utf8",
    });
    assert.ok(existsSync(dummy), "呼び出し元の bundle.ts が消えた");
    assert.equal(readFileSync(dummy, "utf8"), "呼び出し元のダミー");
    return result;
  }

  const success = run();
  assert.equal(success.status, 0, success.stderr);
  assert.match(readFileSync(output, "utf8"), /^export const html:/);

  files.edit("index.html", (text) => text.replace('id="moon"', ""));
  assert.equal(run().status, 1);
  assert.equal(existsSync(output), false);
});

for (const [file, before, after] of [
  ["index.html", 'id="chest"', ""],
  ["index.html", 'id="moon"', ""],
  ["index.html", 'id="star"', ""],
  ["index.html", "#ffe474", "#ffffff"],
  ["index.html", 'href="#band"', 'href="https://outside.invalid"'],
  ["index.html", '<use href="#chest"/>', '<use href="#moon"/>'],
  ["island.svg", "<defs>", "<script>alert(1)</script><defs>"],
  ["chest.css", "url(island.svg)", "url(island.svg),url(https://outside.invalid)"],
  ["chest.js", '"#" + icon', '"#star"'],
]) {
  test(file + " の改変を拒否 " + before, (t) => {
    const files = fixture(t);
    files.edit(file, (text) => text.replace(before, after));
    files.build(false);
  });
}

test("月と星の入れ替えを拒否し前回の出力も残さない", (t) => {
  const files = fixture(t);
  files.build(true);
  files.edit("index.html", (text) =>
    text.replace(/id="(moon|star)"/g, (_, id) => id === "moon" ? 'id="star"' : 'id="moon"'),
  );
  files.build(false);
});

test("装飾だけが届かない場合は背景を参照しない", (t) => {
  const files = fixture(t);
  rmSync(files.island);
  assert.doesNotMatch(files.build(true), /island\.svg|data:image|#palm/);
});

test("台帳を読めなければ同梱しない", (t) => {
  const files = fixture(t);
  rmSync(files.ledger);
  files.build(false);
});

test("検査できない背景と未着の背景を区別する", (t) => {
  const files = fixture(t);
  rmSync(files.island);
  mkdirSync(files.island);
  files.build(false);
});

for (const change of [
  (a) => delete a.source,
  (a) => a.version++,
  (a) => a.use.display = false,
  (a) => a.use.compose = false,
  (a) => a.use.redistribute = true,
  (a) => a.inspection.passed = false,
  (a) => a.required.pop(),
  (a) => a.url = "https://outside.invalid",
]) {
  test("台帳の変更を拒否 " + change, (t) => {
    const files = fixture(t);
    files.edit("assets.json", (text) => {
      const ledger = JSON.parse(text);
      change(ledger);
      return JSON.stringify(ledger);
    });
    files.build(false);
  });
}

test("背景と台帳のハッシュを同時に書き換えても拒否する", (t) => {
  const files = fixture(t);
  files.edit("island.svg", (text) => text.replace("#136399", "#000000"));
  files.edit("assets.json", (text) => {
    const ledger = JSON.parse(text);
    ledger.sha256["island.svg"] = createHash("sha256").update(readFileSync(files.island)).digest("hex");
    return JSON.stringify(ledger, null, 2);
  });
  files.build(false);
});

for (const mode of ["pair", "flip"])
  test(mode + " 開始後に島が届いても次の同梱まで無地のまま遊べる", async (t) => {
    const files = fixture(t);
    rmSync(files.island);
    const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 480, height: 120 }, reducedMotion: "reduce" });
    await page.context().setOffline(true);
    await page.evaluate(() => {
      window.events = [];
      window.ReactNativeWebView = { postMessage: (data) => events.push(JSON.parse(data)) };
    });
    await page.setContent(files.build(true));
    const send = (message) => page.evaluate((data) =>
      window.dispatchEvent(new MessageEvent("message", { data })), JSON.stringify(message));
    const problem = {
      version: 1, attempt: "a7", component: "chestChoice",
      clue: "海賊の宝は星の印の箱にある。どちらかな？",
      choices: [{ id: "left", icon: "moon" }, { id: "right", icon: "star" }],
    };
    await send({ problem, mode });
    await page.waitForFunction(() => events[1]?.type === "ready");
    const before = await page.screenshot();
    assert.equal(await page.locator("#island").count(), 0);
    cpSync("../chest/island.svg", files.island);
    const next = files.build(true);
    assert.match(next, /id="palm"/);
    assert.doesNotMatch(next, /island\.svg|data:image/);
    await send({ problem: { ...problem, choices: [...problem.choices].reverse() }, mode });
    await send({ island: "https://outside.invalid", correct: false, score: 99 });
    assert.ok(before.equals(await page.screenshot()));
    assert.equal(await page.textContent("#clue"), problem.clue);
    assert.deepEqual(await page.locator(".mark").evaluateAll((marks) =>
      marks.map((mark) => mark.getAttribute("href"))), ["#moon", "#star"]);
    if (mode === "flip") {
      await page.click("#next");
      await page.click("#confirm");
    } else await page.click("#boxes button:last-child");
    const { type, ...move } = await page.evaluate(() => events[2]);
    assert.equal(type, "choose");
    assert.equal(move.choice, "right");
    await send({ ...move, correct: false, score: 99 });
    await send({ ...move, correct: true });
    assert.match(await page.innerText("[role=status]"), /^正解/);
    assert.deepEqual(await page.evaluate(() => events.map((e) => e.type)), ["boot", "ready", "choose", "applied"]);
  });
