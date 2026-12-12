---
title: 'ADR 0043：API の鍵は入口ごとに read・operate・admin の範囲で出し、操作を記録する'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-11'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-11']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[API の設計：入口ごとの鍵](../api.md#keys)・[PR #149](https://github.com/hrt-0522/application-creator/pull/149)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

いずれクラウドで動かすので、画面と API に鍵が要る。使うのは本人 1 人だが、画面・CLI・MCP など入口が増える。

{#decision}
## 決めたこと

鍵は人ごとではなく入口（`screen`・`cli`・`mcp`）ごとに出す。範囲は `read`（読むだけ）・`operate`（仕事を動かす）・`admin`（鍵の操作と本番の設定の変更）。サーバーは鍵の SHA-256 だけを持つ。画面はログインの URL の `#` の後ろの鍵を HttpOnly のクッキーに替える。誰が何をしたかを操作の記録に残す。

{#alternatives}
## 選ばなかったもの

- 鍵を 1 つだけにする：漏れたときの影響が大きく、入口ごとに取り消せない
- 人ごとのアカウント：使うのは 1 人なので重すぎる

{#reasons}
## 理由

入口ごとの範囲にすれば、MCP のような入口に admin を渡さずに済む。

{#consequences}
## 影響

- 画面は本人なので admin まで持つ
- 鍵なしで呼べなくなったことは壊す変更として扱った（[ADR 0044](0044-api-breaking-change-exceptions.md)）
