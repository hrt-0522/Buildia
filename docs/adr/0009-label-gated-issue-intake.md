---
title: 'ADR 0009：手持ちのリポジトリでは、ラベル application-creator の Issue だけを拾う'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-08'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-08']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D9・11.1](../basic-design.md#improvement)・[PR #101](https://github.com/hrt-0522/application-creator/pull/101)・[PR #109](https://github.com/hrt-0522/application-creator/pull/109)・[Issue #100](https://github.com/hrt-0522/application-creator/issues/100)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

手持ちのリポジトリ（Textbook Creator など）を取り込み、その Issue を自動で実装したい（M9）。手持ちのリポジトリには、メモや相談など、実装してほしくない Issue も混ざる。

{#decision}
## 決めたこと

人がラベル `application-creator` を付けた Issue だけを拾う。ラベルの無い Issue は見ない。前の名前のラベル `baton` も読む。

{#alternatives}
## 選ばなかったもの

- すべての Issue を拾う：メモや相談まで実装してしまう
- ラベルの名前を `baton` のままにする：人に「名前は Application Creator」と言われ、#109 で変えた

{#reasons}
## 理由

人がはっきり頼んだものだけを動かせば、思わぬ変更が起きない。ラベルは GitHub の画面だけで付け外しできる。

{#consequences}
## 影響

- 拾う数は 1 日の上限で絞る（[ADR 0033](0033-loop-stop-safety.md)）
- 前の名前のラベルを読むのは移る間だけ（[Issue #94](https://github.com/hrt-0522/application-creator/issues/94)）
