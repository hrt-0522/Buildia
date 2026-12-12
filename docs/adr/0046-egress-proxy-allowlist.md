---
title: 'ADR 0046：本物の役のコンテナの通信先を、許可リストのプロキシで絞る'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 9.2](../basic-design.md#sandbox)・[PR #153](https://github.com/hrt-0522/application-creator/pull/153)・[Issue #145](https://github.com/hrt-0522/application-creator/issues/145)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

役のコンテナが外へ自由に出られると、乗っ取られたときに秘密（Claude のトークン）や作業の中身を外へ送れる。

{#decision}
## 決めたこと

本物の役は、外へ直接出られない Docker のネットワーク `application-creator-agents`（internal）にだけ入れる。外へは同じネットワークのプロキシ（`application-creator-egress`）を通る。絞った口（3128）は `api.anthropic.com` とパッケージの置き場の 443 番だけ。Web を読む調査役の口（3129）は公開の名前の 443 番だけ。内側のアドレスや名前は断る。プロキシを起こせなければ、本物の役を動かさない。

{#alternatives}
## 選ばなかったもの

- 通信を絞らない：乗っ取られたときに何でも送れる
- すべての役で Web を断る：調査役が調べられない

{#reasons}
## 理由

役ごとに要る通信だけを通せば、乗っ取られても外へ出せるものが限られる。プロキシは CONNECT だけを扱う小さなプログラムで、検査しやすい。

{#consequences}
## 影響

- 足したい名前は `APPLICATION_CREATOR_EGRESS_ALLOW`
- 確かめは `try_egress.py`
