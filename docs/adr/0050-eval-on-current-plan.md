---
title: 'ADR 0050：評価の実験は、今のプランの利用枠で回す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-11'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-11']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[評価の設計](../evaluation.md#money)・[PR #168](https://github.com/hrt-0522/application-creator/pull/168)・[Issue #165](https://github.com/hrt-0522/application-creator/issues/165)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

本物の役で評価の実験を回すと、利用枠を多く使う。別の API キーや上限を用意するかを決める必要があった。

{#decision}
## 決めたこと

評価の実験は、今のプランの枠で回す（人の決定、2026-12-11）。別の鍵や上限は作らない。最初の実験は、問題のセット `starter@v1` を設定 2 つで 1 回ずつ、並列 1 で回した。

{#alternatives}
## 選ばなかったもの

- 実験用に API キーを用意する：お金がかかる
- 実験専用の上限を作る：今は要らないと人が決めた

{#reasons}
## 理由

品質を確かめるのに要るなら利用枠を使ってよい、という人の方針に沿う。

{#consequences}
## 影響

- 実験は何時間もかかるので、動いている間は Mac の受け口に依頼を重ねない
- 最初の実験の結果は [評価の設計](../evaluation.md#first-real)
