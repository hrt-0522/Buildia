---
title: 'ADR 0007：1 つの常駐（fleet）が、登録したプロダクトをまとめて動かす'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-21'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-21']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D7・8.3](../basic-design.md#orchestration)・[PR #82](https://github.com/hrt-0522/application-creator/pull/82)・[PR #83](https://github.com/hrt-0522/application-creator/pull/83)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

画面からアプリ（プロダクト）を新しく作り、作ったものを選んで直せるようにしたい（M8）。そのために、複数のプロダクトをどう動かすかを決める必要があった。

{#decision}
## 決めたこと

1 つの常駐のランナー（fleet）が、登録したすべてのプロダクトのグラフを 1 つのプロセスで動かす。同時に動かす数は全体で数える。root ごとに 1 つだけ動く（ファイルのロック）。1 つのプロダクトだけを動かす形（`daemon`）も試し用に残す。

{#alternatives}
## 選ばなかったもの

- プロダクトごとに常駐を分ける：同時に動かす数の上限（2）を全体で守れない

{#reasons}
## 理由

8GB の Mac で上限を守るには、1 か所で数える必要がある。

{#consequences}
## 影響

- 新しいプロダクトは、サーバーが `inbox/products/` に依頼を置き、ランナーがリポジトリを作って登録する
- 止めるスイッチや 1 日の上限も、fleet がプロダクトごとに見る（[ADR 0033](0033-loop-stop-safety.md)）
