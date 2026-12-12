---
title: 'ADR 0052：常駐の画面のポートは、一度決まったら同じものを使い続ける'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-11'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-11']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[運用の手順](../operations.md#service)・[PR #24](https://github.com/hrt-0522/application-creator/pull/24)・[PR #86](https://github.com/hrt-0522/application-creator/pull/86)・[PR #175](https://github.com/hrt-0522/application-creator/pull/175)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Mac ではほかのアプリ（Textbook Creator など）も同じようなポートを使う。最初は空いているポートを毎回選んでいたので、作り直しのたびに画面の URL が変わった。

{#decision}
## 決めたこと

ほかのアプリが使っているポートでは常駐させない（空いていれば 8765 から）。一度決まったら、動いている自分のポートか前のポートを使い続ける。ポートが変わったら、ログインの URL を同じ鍵のまま書き直す。

{#alternatives}
## 選ばなかったもの

- 毎回空いているポートを選ぶ：URL が変わり、人のブックマークが切れる
- ポートを固定する：ほかのアプリとぶつかる

{#reasons}
## 理由

ぶつからないことと、URL が変わらないことの両方を満たす。

{#consequences}
## 影響

- 画面の URL は `runs/M8-try/checks.json` の `url`
