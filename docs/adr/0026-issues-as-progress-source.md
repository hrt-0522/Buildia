---
title: 'ADR 0026：進み具合の正本は GitHub の Issue にする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[PR #9](https://github.com/hrt-0522/application-creator/pull/9)・[実装計画](https://github.com/hrt-0522/application-creator/blob/main/notes/plan.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Application Creator 自身の開発の進み具合を、計画の文書と Issue の両方に書くと食い違う。

{#decision}
## 決めたこと

段ごとに Issue（ラベル `段`）を持ち、開いていれば未完了、閉じていれば完了とする。計画の文書には段と Issue の対応だけを書き、状態は書かない。

{#alternatives}
## 選ばなかったもの

- 計画の文書に状態を書く：Issue と食い違う

{#reasons}
## 理由

正本を 1 つにすれば食い違わない。PR の `Closes #N` で自動で閉じる。

{#consequences}
## 影響

- 後に回すことも Issue にする（[ADR 0028](0028-deferred-work-as-issues.md)）
