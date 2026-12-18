import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";

const read = (file) => readFileSync(file, "utf8").replaceAll("\r\n", "\n");
function replace(text, marker, value) {
  if (text.split(marker).length !== 2) throw Error("同梱元の参照を確認してください " + marker);
  return text.replace(marker, () => value);
}
function hash(text) {
  return "'sha256-" + createHash("sha256").update(text).digest("base64") + "'";
}

const svg = readFileSync("../chest/island.svg").toString("base64");
const css = replace(
  read("../chest/chest.css"),
  "url(island.svg)",
  "url(data:image/svg+xml;base64," + svg + ")",
);
const script = read("../chest/chest.js") + "\n" + read("bridge.js");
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
  read("../chest/index.html"),
  '<link rel="stylesheet" href="chest.css">',
  "<style>" + css + "</style>",
);
html = replace(html, '<script defer src="chest.js"></script>', "");
html = replace(html, "</body>", "<script>" + script + "</script></body>");
html = replace(
  html,
  html.match(/<meta http-equiv="Content-Security-Policy" [^>]+>/)?.[0],
  '<meta http-equiv="Content-Security-Policy" content="' + policy + '">',
);
writeFileSync("bundle.ts", "export const html: string = " + JSON.stringify(html) + ";\n");
