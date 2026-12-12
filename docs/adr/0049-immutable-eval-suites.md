---
title: 'ADR 0049：評価の問題のセットは版を付け、一度使ったら書き換えない'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[評価の設計](../evaluation.md#suites)・[PR #163](https://github.com/hrt-0522/application-creator/pull/163)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

問題を書き換えると、前の実験の点と比べられなくなる。

{#decision}
## 決めたこと

問題のセットは `evals/suites/<名前>/v<版>/` に置き、一度使ったら書き換えない。直すなら新しい版を作り、`tools/lock_suite.py` で台帳（`evals/suites.lock.json`）に中身の SHA-256 を足す。テストが書き換えを見つける。

{#alternatives}
## 選ばなかったもの

- 問題をその場で直す：過去の点の意味が変わる

{#reasons}
## 理由

版と台帳があれば、どの点がどの問題で出たかが確かめられる。

{#consequences}
## 影響

- 問題の中身は作らせるプロダクトのコードなので、ruff の対象から外した
