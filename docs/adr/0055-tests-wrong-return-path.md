---
title: 'ADR 0055：実装役が「テストが誤り」と返したら、テスト作成役に戻す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-17'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-17']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 8.1](../basic-design.md#orchestration)・[PR #52](https://github.com/hrt-0522/application-creator/pull/52)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

テスト作成役のテストが誤っていると、実装役は何度直しても CI を通せない。実装役にテストを直させると、書いてよい場所の約束が崩れる。

{#decision}
## 決めたこと

実装役は、構造化した出力で `implemented` か `tests_wrong` を返す。`tests_wrong` なら、ランナーは実装の変更を捨てて実装の前に戻し、根拠を付けてテスト作成役に戻す。そのあと、テストが先に落ちるゲートからやり直す。戻すのは 2 回まで（超えたら人の確認待ち）。

{#alternatives}
## 選ばなかったもの

- 実装役にテストを直させる：自分に都合のよいテストに変えられる
- 戻り道を持たない：同じ失敗で止まり、人の確認待ちが増える

{#reasons}
## 理由

テストが本当に誤りかはモデルに決めさせず、直したテストをゲートと CI が確かめる。

{#consequences}
## 影響

- 戻しすぎを防ぐため、2 回で止める
