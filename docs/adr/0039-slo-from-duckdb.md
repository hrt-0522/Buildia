---
title: 'ADR 0039：人から見た 5 つの SLO を、記録から DuckDB で計算し、予算の減り方で知らせる'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[監視の目標（SLO）](../slo.md)・[PR #141](https://github.com/hrt-0522/application-creator/pull/141)・[PR #160](https://github.com/hrt-0522/application-creator/pull/160)・[Issue #114](https://github.com/hrt-0522/application-creator/issues/114)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

常駐が止まっても、人が気づくのは遅い。何を見て、いつ知らせるかを決める必要があった。

{#decision}
## 決めたこと

人から見た良し悪しで、5 つの SLO を持つ。`fleet_up`（fleet が止まらない）・`recovery`（落ちても 2 分以内に戻る）・`intake`（入口の Issue を 15 分以内に仕分ける）・`merge_on_green`（CI が通っていないものをマージしない、100%）・`fresh_deploy`（新しいコードで動く）。28 日の移動窓で、OTLP の記録（出来事）から DuckDB で計算し、予算の減り方で知らせる。設計どおりの待ちは止まったに数えない。予算を使い切ったら、新しい機能より信頼性を先にする。

{#alternatives}
## 選ばなかったもの

- CPU やメモリなどの中の数字を目標にする：人が困ることと合わない
- 外の監視のサービスを使う：Mac の上では重い

{#reasons}
## 理由

人が困る 5 つに絞れば、知らせが意味を持つ。DuckDB はファイルを直接読め、外のサービスが要らない。

{#consequences}
## 影響

- 目標の値は仮。28 日の窓を 2 回測ってから見直す
- プロダクトの SLO の知らせは Issue にし、SLO ごとに改善項目にまとめる（#160）
