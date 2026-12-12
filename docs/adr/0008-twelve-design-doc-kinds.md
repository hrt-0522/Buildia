---
title: 'ADR 0008：プロダクトの設計書は全プロダクトで同じ 12 種類にし、1 種類に 1 スキル'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-08'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-08']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D8・5.3](../basic-design.md#graph)・[PR #98](https://github.com/hrt-0522/application-creator/pull/98)・[Issue #96](https://github.com/hrt-0522/application-creator/issues/96)・[Issue #97](https://github.com/hrt-0522/application-creator/issues/97)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

人の方針（2026-12-08）：開発はウォーターフォールとアジャイルの間。設計をガチガチに決めなくてよいが、設計書の種類はどのアプリでも同じにしたい。設計の役に、設計書ごとのスキルを持たせたい。

{#decision}
## 決めたこと

プロダクトの設計書は、どのプロダクトでも同じ 12 種類を同じ見出しで持つ。基本設計書・画面・API・データモデル・クラス図・シーケンス図・インフラ・テスト設計・運用監視・詳細設計・セキュリティ・ADR。1 種類に 1 スキル（`skills/<種類>/`）を作る。中身の深さはプロダクトごとに変えてよく、決まっていないところは「未定」と書いてよい。形はプログラムが検査する。

{#alternatives}
## 選ばなかったもの

- 最初の案の 10 種類：人がセキュリティと ADR を足した
- 種類をプロダクトごとに決める：比べられず、役の指示やスキルを使い回せない
- 状態遷移図・設定・非機能目標を別の種類にする：データモデル・インフラ・基本設計書の中に入れて、種類を増やしすぎないようにした

{#reasons}
## 理由

種類と見出しがそろうと、役もスキルも検査もすべてのプロダクトで同じものが使える。人もどのプロダクトでも同じ所を見ればよい。

{#consequences}
## 影響

- 最初は枠組み（一覧・ひな形・スキル・形の検査）だけを作った。役の流れへの組み込みは [Issue #97](https://github.com/hrt-0522/application-creator/issues/97)
- 12 種類はのちに 32 本の文書の表の行に載せた（[ADR 0037](0037-thirty-two-document-catalog.md)）
- インフラの設計書はクラウドに依らない書き方にする（[ADR 0036](0036-cloud-neutral-infra-design.md)）
