---
title: 'ADR 0048：外からの採点は、役に隠した受け入れテストを主にし、LLM の採点は参考にだけ使う'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[評価の設計](../evaluation.md#principles)・[PR #162](https://github.com/hrt-0522/application-creator/pull/162)・[PR #163](https://github.com/hrt-0522/application-creator/pull/163)・[PR #164](https://github.com/hrt-0522/application-creator/pull/164)・[Issue #117](https://github.com/hrt-0522/application-creator/issues/117)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

ループの中の関門（CI など）が甘いと、正しくないものも main に入る。関門の甘さと、役の設定の良し悪しを、ループの外から測る必要があった。

{#decision}
## 決めたこと

問題のセットを役に解かせ、役に見せない受け入れテスト（`hidden/`）を、マージしたあとの main に写して別のコンテナで動かす。これを主な点にする。LLM の採点役の点は参考で、関門にも、設定を選ぶ決め手にも使わない。人の採点と LLM の採点の合い方（カッパ）も見る。関門を通ったのに受け入れテストが落ちたら、関門の甘さ（`gate_leak`）として数える。

{#alternatives}
## 選ばなかったもの

- LLM の採点を主にする：合否をモデルに決めさせることになる
- 役に見えるテストで採点する：役がテストに合わせるだけになる

{#reasons}
## 理由

答えを隠せば、役が答えに合わせられない。プログラムの採点は再現できる。

{#consequences}
## 影響

- 実験は本番と分け、別の置き場と手元の git で動かす
- 案の採用は人だけ（[ADR 0011](0011-human-adopts-config-changes.md)）
