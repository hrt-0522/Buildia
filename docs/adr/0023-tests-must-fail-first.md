---
title: 'ADR 0023：テストを先に書き、実装の前に落ちることをゲートで確かめる'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 7 節](../basic-design.md#gates)・[PR #11](https://github.com/hrt-0522/application-creator/pull/11)・[PR #51](https://github.com/hrt-0522/application-creator/pull/51)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

テスト作成役が、何も検査しないテストを書くことがある。そうすると、実装が何であっても CI が通る。

{#decision}
## 決めたこと

テスト作成役のテストが、実装の前に落ちることをゲートで確かめる。落ちなければテスト作成役に直させる。結合タスクは、計画を立てたときのコミット（この機能の実装が無い状態）にテストを重ねて確かめる。Application Creator 自身の開発も、テストを先に書き、落ちることを確かめてから実装する。コミットは分けなくてよい。

{#alternatives}
## 選ばなかったもの

- ゲートを持たない：何も検査しないテストを止められない
- テストを先に書いたコミットを分ける決まり：#11 で外した（PR の説明に「先に落ちたこと」を書けば足りる）

{#reasons}
## 理由

先に落ちるテストは、少なくとも何かを検査している。プログラムで確かめられる。

{#consequences}
## 影響

- テストが誤りなら実装役から戻す（[ADR 0055](0055-tests-wrong-return-path.md)）
