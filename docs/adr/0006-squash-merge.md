---
title: 'ADR 0006：マージは squash にする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D6・10.2](../basic-design.md#github)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

タスクごとのブランチと PR を、どの方式で main に入れるかを決める必要があった。エージェントは CI が落ちるたびに直しのコミットを積む。

{#decision}
## 決めたこと

squash マージにする。PR のタイトルを Conventional Commits の形にし、それが main のコミットになる。

{#alternatives}
## 選ばなかったもの

- マージコミット：直しの途中のコミットが main の履歴に残り、読みにくい
- rebase マージ：途中のコミットがそのまま並ぶ。スタックド PR の付け替えとも合わせにくい

{#reasons}
## 理由

1 タスク = 1 PR = main の 1 コミットになり、履歴とタスクが対応する。戻すときも 1 コミットで済む。

{#consequences}
## 影響

- スタックド PR は、依存元が squash で入ったあと `git rebase --onto` で付け替える（[ADR 0024](0024-stacked-prs.md)）
- Application Creator 自身の開発も squash マージにしている
