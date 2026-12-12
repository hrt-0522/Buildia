---
title: 'ADR 0051：人の採点は、成果物がある程度できてから頼む'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-11'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-11']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[Issue #170](https://github.com/hrt-0522/application-creator/issues/170)・[評価の設計](../evaluation.md#judge)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

評価の画面で、人が実行に点を付けられる。LLM の採点との合い方を見るには人の点が要る。

{#decision}
## 決めたこと

人の採点は、成果物がある程度できあがってから頼む（人の決定、2026-12-11）。それまでは人に頼まず、機械の採点で進める。

{#alternatives}
## 選ばなかったもの

- 今すぐ頼む：成果物が小さく、採点の意味が薄い

{#reasons}
## 理由

人の時間は、見る価値がある成果物ができてから使う。

{#consequences}
## 影響

- LLM の採点と人の採点の合い方は、それまで測れない
