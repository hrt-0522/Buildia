---
title: 'ADR 0019：技術の選定：Python と uv、FastAPI、React、SQLite'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 3 節](../basic-design.md#stack)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Application Creator を何で作るかを決める必要があった。Mac 1 台で動き、外のサービスに頼らないことが前提。

{#decision}
## 決めたこと

言語は Python 3.12 以上と uv。型は pydantic のモデル 1 つから JSON Schema・検査・HTML の元を作る。サーバーは FastAPI。画面は React・TypeScript・Vite・Tailwind。状態は SQLite（WAL）。GitHub は REST API（httpx）と git。コンテナは Docker の API（Python の docker ライブラリ）。設計物の HTML は markdown-it-py で作り、Jinja2 は使わない。

{#alternatives}
## 選ばなかったもの

- 状態を外のデータベース（PostgreSQL など）に置く：Mac 1 台では外のサービスが増えるだけ
- 画面をサーバーで描く：タスクの依存の図やトレースの時間軸など、動きのある画面が要る
- Jinja2：表が小さく、道具を足すほどではない

{#reasons}
## 理由

Agent SDK が Python で使える。1 つのモデルから型・検査・文書を作れば、ずれが起きない。SQLite はファイル 1 つで、同時の更新と画面の絞り込みに耐える。

{#consequences}
## 影響

- 画面のビルドの結果もコミットする（Mac では Node なしで動かすため）
- クラウドに移るときは、状態の置き場を見直す
