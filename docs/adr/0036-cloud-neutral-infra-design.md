---
title: 'ADR 0036：インフラの設計書はクラウドに依らない形で書く'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-09'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-09']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[設計書の種類（ADR 0008）](0008-twelve-design-doc-kinds.md)・[PR #98](https://github.com/hrt-0522/application-creator/pull/98)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

最初の案では、プロダクトのインフラの設計書を AWS 前提にしていた。人の指示（2026-12-09）：載せ先は AWS とは限らない。GCP・Azure・オンプレもあり得る。

{#decision}
## 決めたこと

インフラの設計書は、論理構成を本体にする。載せ先（AWS・GCP・Azure・オンプレ）ごとの対応は、表の節に分けて書く。IaC は Terraform や OpenTofu などを使う。

{#alternatives}
## 選ばなかったもの

- AWS 前提で書く：ほかの載せ先に移るときに書き直しになる

{#reasons}
## 理由

論理構成を本体にすれば、載せ先を変えても設計の中心は変わらない。

{#consequences}
## 影響

- AWS を使うタスクのテストには、引き続き AWS Emulator を使う（[ADR 0017](0017-aws-emulator-for-aws-tasks.md)）
- Application Creator 自身のクラウドへの載せ（Cloud Run など）は、まだしない（人の指示、2026-12-12）
