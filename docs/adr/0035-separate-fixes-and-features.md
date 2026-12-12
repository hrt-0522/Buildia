---
title: 'ADR 0035：直しと機能の追加を分け、機能の追加は要件定義から流す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-08'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-08']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 11.4](../basic-design.md#improvement)・[PR #64](https://github.com/hrt-0522/application-creator/pull/64)・[PR #108](https://github.com/hrt-0522/application-creator/pull/108)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

入口の Issue には、不具合の直しと新しい機能の頼みが混ざる。機能の追加を直しと同じ短い流れで作ると、要件と設計が抜ける。

{#decision}
## 決めたこと

起票役が、Issue を直しか機能の追加かに仕分ける。直しは改善項目（再現・期待・範囲）にしてタスクの流れに入れる。機能の追加は、Issue を要求書として要件定義から流す（機能のグラフ）。

{#alternatives}
## 選ばなかったもの

- すべて直しとして扱う：機能に要件と設計が無いまま入る
- 人が仕分ける：人の判断が増える

{#reasons}
## 理由

仕分けは推論が要るのでエージェントに、その後の流れは決まった手順なのでプログラムに任せる。

{#consequences}
## 影響

- 仕分けの誤りは、試しの道具（`try_adopt.py` の 4 つめの引数）で確かめる
