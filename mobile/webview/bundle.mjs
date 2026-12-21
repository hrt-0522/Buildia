import { createHash } from "node:crypto";
import { lstatSync, readFileSync, rmSync, writeFileSync } from "node:fs";

// 起動した場所に関係なく、このスクリプトの隣にある前回の生成物だけを除く。
const output = new URL("./bundle.ts", import.meta.url);
rmSync(output, { force: true });

function checked(file, digest, optional = false) {
  const source = new URL(file, import.meta.url);
  const stat = lstatSync(source, { throwIfNoEntry: false });
  if (!stat && optional) return null;
  if (!stat?.isFile()) throw Error("同梱元がありません " + file);
  const bytes = readFileSync(source);
  if (createHash("sha256").update(bytes).digest("hex") !== digest)
    throw Error("許可した版と一致しません " + file);
  return bytes.toString("utf8").replaceAll("\r\n", "\n");
}

// 台帳自体も固定する。素材と台帳を一緒に差し替えても許可しない。
const ledger = JSON.parse(checked(
  "../chest/assets.json",
  "d9c1fbd50e40a1802ab6591cb640291bc9b4c252926f596b1269745850ed366f",
));
const { display, compose, redistribute } = ledger.use;
if (!display || !compose || redistribute || ledger.inspection.passed !== true)
  throw Error("宝箱の表示・合成の条件を確認してください");

function replace(text, marker, value) {
  if (text.split(marker).length !== 2) throw Error("同梱元の参照を確認してください " + marker);
  return text.replace(marker, () => value);
}
function hash(text) {
  return "'sha256-" + createHash("sha256").update(text).digest("base64") + "'";
}

// HTML は印だけでなく、共通の部品、参照先、合成用テンプレートを含めて照合する。
const read = (name) => checked("../chest/" + name, ledger.sha256[name]);
const template = read("index.html");
const island = checked("../chest/island.svg", ledger.sha256["island.svg"], true);
const bridge = checked("bridge.js", "510e52fde661b9cbd529911ce92d9ba6c6992eb1702cfb9c946461d8bde3bcfb");
const script = read("chest.js") + "\n" + bridge;

// 背景も最初から DOM に置き、開始後の画像読み込みをなくす。
let css = replace(read("chest.css"), "url(island.svg)", "none");
if (island) {
  css += `
    #island { position: fixed; inset: 0; overflow: hidden; z-index: -1; pointer-events: none }
    #island svg { width: 100%; height: 100%; display: block }
    @media (orientation: landscape) {
      #island svg { height: 310%; position: relative; top: 49%; transform: translateY(-49%) }
    }`;
}
const policy = [
  "default-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
  "connect-src 'none'",
  "frame-src 'none'",
  "object-src 'none'",
  "img-src data:",
  "style-src " + hash(css),
  "script-src " + hash(script),
].join("; ");
let html = replace(
  template,
  '<link rel="stylesheet" href="chest.css">',
  "<style>" + css + "</style>",
);
if (island) html = replace(html, "<body>", '<body><div id="island" aria-hidden="true">' + island + "</div>");
html = replace(html, '<script defer src="chest.js"></script>', "");
html = replace(html, "</body>", "<script>" + script + "</script></body>");
html = replace(
  html,
  html.match(/<meta http-equiv="Content-Security-Policy" [^>]+>/)?.[0],
  '<meta http-equiv="Content-Security-Policy" content="' + policy + '">',
);
writeFileSync(output, "export const html: string = " + JSON.stringify(html) + ";\n");
