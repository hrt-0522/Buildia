---
title: 'ADR 0021：利用枠の上限では、戻る時刻まで待つ'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 8.3](../basic-design.md#orchestration)・[スパイクの結果](https://github.com/hrt-0522/application-creator/blob/main/notes/spikes.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

プランの利用枠には上限がある。上限に届いたときにどうするかを決める必要があった。

{#decision}
## 決めたこと

利用枠の上限の返事（`RateLimitEvent` の `rejected`）が来たら、ランナー全体で新しい実行を起こすのを止め、戻る時刻まで待つ。戻る時刻が分からないときは、間隔を延ばしながら確かめる。下のモデルに落とさない。

{#alternatives}
## 選ばなかったもの

- 下のモデルに自動で落とす：質が黙って変わる
- API キーに切り替えて続ける：人が待つ以外の選択肢はないと決めた

{#reasons}
## 理由

利用枠は時間で戻る。待てば質を保ったまま続けられる。

{#consequences}
## 影響

- 待ちは「止まった」に数えない（SLO）。待ちの長さは別のメトリクスで見る
- スパイク 1 で `utilization` は届かないと分かったので、`rejected` を受けてから待つ
