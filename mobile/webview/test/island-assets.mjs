import assert from "node:assert/strict";
import { test } from "node:test";
import { cpSync, mkdtempSync, rmSync, appendFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { chromium } from "playwright-core";
import { html } from "../islandBundle.ts";

for (const file of ["art.js", "map.css", "play.js"])
  test("島の未確認の差し替えを拒む " + file, (t) => {
    const dir = mkdtempSync(join(tmpdir(), "buildia-islands-"));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const cwd = join(dir, "webview");
    cpSync("bundle-islands.mjs", join(cwd, "bundle-islands.mjs"));
    cpSync("../islands", join(dir, "islands"), { recursive: true });
    const bundle = () => spawnSync(process.execPath, ["bundle-islands.mjs"], { cwd });
    assert.equal(bundle().status, 0);
    appendFileSync(join(dir, "islands", file), " ");
    assert.notEqual(bundle().status, 0);
    assert.equal(existsSync(join(cwd, "islandBundle.ts")), false);
  });
test("島の CSP は未許可の画像・実行・通信を遮断。保存先や端末機能を渡さない", async (t) => {
  const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
  t.after(() => browser.close());
  const page = await browser.newPage();
  await page.context().setOffline(true);
  await page.evaluate(() => {
    window.Probe = XMLHttpRequest;
    window.ReactNativeWebView = { postMessage() {} };
  });
  await page.setContent(html);
  const blocked = await page.evaluate(async () => {
    const violations = [];
    addEventListener("securitypolicyviolation", (e) => violations.push(e.effectiveDirective));
    const script = document.createElement("script");
    script.textContent = "window.executed=true";
    document.body.append(script);
    new Image().src = "https://example.invalid/blocked";
    const request = new window.Probe();
    request.open("GET", "https://example.invalid/blocked");
    request.send();
    await new Promise((resolve) => setTimeout(resolve, 100));
    return {
      violations,
      hidden: ![
        window.executed,
        window.localStorage,
        window.sessionStorage,
        window.indexedDB,
        window.caches,
        window.open,
        navigator.mediaDevices,
        navigator.geolocation,
        navigator.clipboard,
        navigator.share,
      ].some(Boolean),
    };
  });
  assert.ok(blocked.hidden);
  assert.deepEqual(blocked.violations.sort(), ["connect-src", "img-src", "script-src-elem"]);
});
