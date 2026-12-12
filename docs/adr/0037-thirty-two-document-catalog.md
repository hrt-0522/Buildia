---
title: 'ADR 0037：文書は 32 本の標準の型でそろえ、表の抜けをテストで止める'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[文書の一覧](../documents.md)・[PR #127](https://github.com/hrt-0522/application-creator/pull/127)・[PR #129](https://github.com/hrt-0522/application-creator/pull/129)・[Issue #112](https://github.com/hrt-0522/application-creator/issues/112)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

観測と評価の基盤を入れる案を出したあと、人に「Textbook Creator の設計書を本当に全部読んだか」と言われた。読み直すと、Textbook Creator の本質は 32 本の標準の文書の表だった。Application Creator 自身の文書には、抜けがあっても分からなかった。

{#decision}
## 決めたこと

文書を 32 本の標準の型（arc42 の 12 節に、ISO/IEC 25010・ISO/IEC/IEEE 29148・運用と守り・観測と評価とデータを足したもの）でそろえる。各行に「ある（リンク）」「まだ（#Issue）」「要らない（理由）」のどれかを必ず書く。表の形と抜けはテストが確かめる。プロダクトにも同じ表を持たせ、12 種類の設計書を表の行に載せる。

{#alternatives}
## 選ばなかったもの

- 文書の種類を決めず、要るときに書く：何が抜けているか分からない
- 12 種類の設計書だけにする：運用・品質・関係者などの文書が抜ける

{#reasons}
## 理由

Textbook Creator と同じ型にすれば、お手本と比べられ、取り込んだ Textbook Creator の表も読める。「まだ」を Issue につなげば、抜けが残ることを隠さずに持てる。

{#consequences}
## 影響

- 段 M10〜M17 の順を、この表に合わせて組み直した
- 文書の鮮度も CI で見る（[ADR 0038](0038-docs-freshness-ci.md)）
