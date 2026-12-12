---
title: 'ADR 0005：同時に動かすエージェントは全体で 2 つまで'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D5・8.2](../basic-design.md#orchestration)・[PR #27](https://github.com/hrt-0522/application-creator/pull/27)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

動かす Mac は MacBook Air（M3、メモリ 8GB）。要件では同時に 3 つを考えていたが、Colima の VM・macOS・ブラウザ・Application Creator 自身がメモリを分け合う。

{#decision}
## 決めたこと

同時に動くエージェントのコンテナを、プロダクトの数にかかわらず全体で 2 つまでにする。コンテナごとにメモリの上限（1.5GB）を付ける。VM の空きメモリが 2GB を切ったら、2 に届いていなくても次のコンテナを待たせる。

{#alternatives}
## 選ばなかったもの

- 3 つのまま：8GB では足りず、スワップや OOM で全体が遅くなる
- 1 つだけ：依存の無いタスクを並べて進められない

{#reasons}
## 理由

スパイク 1 と M4 の確かめで、役のコンテナは小さなタスクで 225〜300MB だった。プロダクトのテストやエミュレーターの分を見込むと、2 つが安全な上限になる。

{#consequences}
## 影響

- 複数のプロダクトを動かすときも、全体で 2 つに数える（[ADR 0007](0007-one-fleet-for-all-products.md)）
- 大きなプロダクトで測ったら、見直す
