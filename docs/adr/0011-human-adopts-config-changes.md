---
title: 'ADR 0011：評価の結果から本番の設定を変えるのは、人の採用だけ'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D11・12.4](../basic-design.md#proposals)・[PR #167](https://github.com/hrt-0522/application-creator/pull/167)・[Issue #119](https://github.com/hrt-0522/application-creator/issues/119)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

評価の実験で、役の設定（モデル・指示など）を比べられるようになった（M15）。良い設定が見つかったとき、本番にどう入れるかを決める必要があった。

{#decision}
## 決めたこと

設定の直しの案は、プログラムが機械の採点だけで出す。本番の設定（`<root>/config/active.json`）を変えるのは、人が API か画面で採用したときだけ。1 つ前に戻せる。案の基準が今の本番と違えば採用できない。採用は、ランナーが次に起きたときに効く。

{#alternatives}
## 選ばなかったもの

- 案が良ければ自動で採用する：合否や採否をプログラムやエージェントが自分で決めることになり、要件に反する
- LLM の採点で案を出す：LLM の採点は参考のみ（[ADR 0048](0048-hidden-acceptance-tests-primary-grader.md)）

{#reasons}
## 理由

合否をエージェントに判断させないという約束を、設定の変更にも当てはめた。人が採否を持てば、評価の誤りで本番が黙って変わることがない。

{#consequences}
## 影響

- 本番の設定を書くのは `adapters/proposals.py` の `adopt` と `rollback` だけで、呼ぶのはサーバーの API だけ（`tests/test_no_automatic_adoption.py` が守る）
- 採用・見送り・巻き戻しは admin の鍵の範囲（[ADR 0043](0043-scoped-api-keys.md)）
