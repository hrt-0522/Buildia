---
title: 'ADR 0002：設計物をプロダクトのリポジトリにも入れる（Docs as Code）'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D2](../basic-design.md#decisions)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

要件定義書・設計書・タスク一覧などの設計物を、どこに置くかを決める必要があった。Application Creator の置き場だけに持つと、プロダクトのコードと設計がずれていく。

{#decision}
## 決めたこと

設計物は、プロダクトのリポジトリ（`docs/baton/`）にも入れる。コードと同じ PR で変え、同じ履歴で追えるようにする。人が読む HTML も、ランナーが同じコミットに入れる。

{#alternatives}
## 選ばなかったもの

- Application Creator の置き場（`<root>`）だけに持つ：プロダクトだけを見た人や別の道具から設計が見えない
- Wiki や外のサービスに置く：コードの変更と一緒に直せず、古くなる

{#reasons}
## 理由

Docs as Code にそろえると、設計の変更もレビューと CI の対象になる。フェーズの間は設計物だけを受け渡す、という方針とも合う。

{#consequences}
## 影響

- 役ごとの「書いてよい場所」に `docs/baton/` が入る
- 並べて動かすタスクが同じ HTML を書かないよう、作るのは変わったページだけにした（基本設計書 8.1）
- フォルダの名前 `docs/baton/` は前の名前のまま。変えるかは [Issue #94](https://github.com/hrt-0522/application-creator/issues/94) で扱う
