---
title: 'ADR 0025：マージの関門はブランチ保護ではなくランナーが持つ'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 10.2](../basic-design.md#github)・[PR #20](https://github.com/hrt-0522/application-creator/pull/20)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

GitHub Free のプライベートリポジトリでは、ブランチ保護（CI の合格を必須にする設定）が使えない。

{#decision}
## 決めたこと

GitHub の設定に頼らず、ランナーが関門になる。main に書けるのはランナーだけ。ランナーは、PR の先端のコミットで CI のチェックがすべて成功したことを API で確かめてから、そのコミットを指定してマージする。確かめた結果を記録に残す。main に直接 push しない。

{#alternatives}
## 選ばなかったもの

- 有料のプランにしてブランチ保護を使う：お金がかかり、プロダクトごとに設定が要る
- 関門を持たない：CI を通っていないものが main に入る

{#reasons}
## 理由

エージェントには書き込み権限が無いので、ランナーが関門になれば十分に守れる。

{#consequences}
## 影響

- 「CI が通っていないコミットをマージしない」を SLO `merge_on_green`（100%）にした
