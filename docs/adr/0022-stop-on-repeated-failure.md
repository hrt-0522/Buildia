---
title: 'ADR 0022：同じ失敗が 2 回続いたら止め、人の確認待ちにする（フィンガープリント）'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 11.2](../basic-design.md#improvement)・[PR #23](https://github.com/hrt-0522/application-creator/pull/23)・[PR #31](https://github.com/hrt-0522/application-creator/pull/31)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

エージェントが直せない失敗に当たると、同じ失敗を何度も繰り返して利用枠を使い切る。

{#decision}
## 決めたこと

失敗にフィンガープリント（テストの名前や誤りの形から作る印）を付ける。同じフィンガープリントの失敗が 2 回続いたら、そのタスクを止めて人の確認待ちにする。依存しないタスクは進める。

{#alternatives}
## 選ばなかったもの

- 回数の上限だけで止める：違う失敗で進んでいるのか、同じところで回っているのか分からない

{#reasons}
## 理由

同じ失敗を見分ければ、進んでいるやり直しは止めずに済み、回り続けるものだけを止められる。

{#consequences}
## 影響

- GitHub Actions のログでも同じテストの失敗が同じ印になるようにした（#31）
- ぶれる失敗でも回り続けないようにした（#72）
