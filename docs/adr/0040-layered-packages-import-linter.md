---
title: 'ADR 0040：コードを層に分け、import の向きを検査する'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 2 節](../basic-design.md#overview)・[PR #1](https://github.com/hrt-0522/application-creator/pull/1)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

コンテナの中で動くコードと、外の世界とのつなぎと、判断の決まりが混ざると、コンテナの中に外のつなぎが入りこんだり、テストしにくくなったりする。

{#decision}
## 決めたこと

`src/application_creator/` を層に分ける。`core`（ほかに依存しない）・`agent`（コンテナの中。core だけ）・`adapters`（外の世界とのつなぎ。core だけ）・`runner`・`server`（互いを import しない）・`evaluation`（runner の上に乗る。runner と server からは import しない）。向きは import-linter で検査する。

{#alternatives}
## 選ばなかったもの

- 層を分けず、約束で守る：いつか破れる

{#reasons}
## 理由

向きを機械で検査すれば、破れたときに CI が止める。core を純粋にすれば、決まりをテストしやすい。

{#consequences}
## 影響

- 新しい層（たとえば画面・CLI・MCP の client）を足すときは、約束も足す
