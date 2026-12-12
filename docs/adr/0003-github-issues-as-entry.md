---
title: 'ADR 0003：運用の入口を GitHub Issues にそろえる'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D3・11.1](../basic-design.md#improvement)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

直してほしいこと・足してほしい機能・CI や E2E の失敗・依存の更新など、改善の種がいろいろな所から来る。入口がばらばらだと、拾い漏れや二重の対応が起きる。

{#decision}
## 決めたこと

改善の入口を GitHub Issues にそろえる。人は Issue を立てる。プログラムやエージェントが見つけたものも Issue にする。ランナーは Issue を拾って、直しか機能の追加かを仕分ける。

{#alternatives}
## 選ばなかったもの

- 画面だけに入口を持つ：GitHub の外で完結し、プロダクトの履歴と離れる
- シグナルごとに別の入口（CI の失敗は直接、依存の更新は別の仕組み）：仕組みが増え、同じことを二重に直す

{#reasons}
## 理由

GitHub はもともと PR と CI の置き場で、人も見慣れている。入口を 1 つにすると、拾い方・重なりの見分け（フィンガープリント）・記録を 1 つにできる。

{#consequences}
## 影響

- 拾う Issue はラベルで絞る（[ADR 0009](0009-label-gated-issue-intake.md)）
- 起票役が、直しか機能の追加かを仕分ける（[ADR 0035](0035-separate-fixes-and-features.md)）
