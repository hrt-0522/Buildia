---
title: 'ADR 0018：Claude Agent SDK をプランの利用枠で動かし、認証を差し替えられるようにする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 3・9.3 節](../basic-design.md#stack)・[スパイクの結果](https://github.com/hrt-0522/application-creator/blob/main/notes/spikes.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

エージェントを何で動かすか、何で支払うかを決める必要があった。人は Claude のサブスクリプションの利用枠で動かしたい。

{#decision}
## 決めたこと

コンテナの中で Claude Agent SDK（Python）を動かす。認証はプランのトークン（`CLAUDE_CODE_OAUTH_TOKEN`、キーチェーンから取り出す）にする。設定 1 か所で、プランのトークンと API キーを切り替えられるようにする。

{#alternatives}
## 選ばなかったもの

- API キーで定価を払う：人がサブスクリプションの枠で動かすと決めた
- 自前のエージェントのループ：構造化した出力・フック・メッセージの流れを作り直すことになる

{#reasons}
## 理由

スパイク 1 で、プランのトークンで動き、構造化した出力とフックが使えると確かめた。Anthropic の方針が変わっても、コードを直さずに切り替えられる。

{#consequences}
## 影響

- 利用枠の上限では待つ（[ADR 0021](0021-wait-on-usage-limit.md)）
- 評価の実験も同じ枠で回す（[ADR 0050](0050-eval-on-current-plan.md)）
