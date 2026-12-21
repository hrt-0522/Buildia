import { createHash } from "node:crypto";
import { lstatSync, readFileSync, rmSync, writeFileSync } from "node:fs";

const dest = new URL("./islandBundle.ts", import.meta.url);
rmSync(dest, { force: true });
// Buildia #292。画面・印・処理の全てが自作で表示、合成、同梱配布用。変更時は絵と処理を再確認する。
const assets = {
  "art.js": "08a35dea7ce11b1869e41917a4b52ff9356e46f8ebbea2764f122f659f0dafc6",
  "map.css": "b1f5839784d51e414fd4c712a071e4c815e0b598529c05aeac44f63f92790b8d",
  "play.js": "320ecbbd3d19edb90b6aa59e102aeefa91f823628cce2edc551164560081dccb",
};
function checked(name) {
  const file = new URL("../islands/" + name, import.meta.url);
  if (!lstatSync(file).isFile()) throw Error(name);
  const bytes = readFileSync(file);
  if (createHash("sha256").update(bytes).digest("hex") !== assets[name]) throw Error("未確認の版 " + name);
  return bytes.toString("utf8").replaceAll("\r\n", "\n");
}
function hash(input) {
  return "'sha256-" + createHash("sha256").update(input).digest("base64") + "'";
}
const css = checked("map.css");
const js = checked("art.js") + "\n" + checked("play.js");
const csp = `default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; frame-src 'none'; object-src 'none'; img-src 'none'; style-src ${hash(css)}; script-src ${hash(js)}`;
const html = `<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${csp}"><meta name="viewport" content="width=device-width,initial-scale=1"><title>5つの島と宝の地図</title><style>${css}</style></head><body><main></main><script>${js}</script></body></html>`;
writeFileSync(dest, "export const html: string = " + JSON.stringify(html) + ";\n");
