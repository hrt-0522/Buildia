---
title: 'ADR 0027：開発の約束を、Application Creator が作るプロダクトにも当てはめる'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[PR #10](https://github.com/hrt-0522/application-creator/pull/10)・[要件定義書](../requirements.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Application Creator 自身は Issue・PR・CI・テスト先行で作っている。作るプロダクトがそれと違うと、品質の基準がそろわない。

{#decision}
## 決めたこと

Issue → ブランチ → テストを先に書く → 実装 → PR → CI → squash マージ、という約束を、プロダクトにも同じく持たせる。

{#alternatives}
## 選ばなかったもの

- プロダクトはエージェントの好きに作らせる：品質も進み具合も追えない

{#reasons}
## 理由

同じ約束にすると、同じ検査と記録が使える。自分で守っている約束をプロダクトにも求める方が筋が通る。

{#consequences}
## 影響

- 土台役が、プロダクトに CI と約束の土台を書く
