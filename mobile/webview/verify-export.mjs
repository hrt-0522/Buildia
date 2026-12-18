import { readFileSync, statSync } from "node:fs";
import assert from "node:assert/strict";

const { fileMetadata } = JSON.parse(readFileSync("dist/metadata.json", "utf8"));
for (const os of ["ios", "android"]) {
  const { bundle } = fileMetadata[os];
  assert.ok(bundle.startsWith("_expo/static/js/" + os + "/"));
  assert.ok(statSync("dist/" + bundle).size > 0);
}
