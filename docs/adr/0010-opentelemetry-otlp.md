---
title: 'ADR 0010：観測の記録は、型で固めた約束と OpenTelemetry の OTLP で出す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 D10](../basic-design.md#decisions)・[観測の設計](../observability.md)・[PR #134](https://github.com/hrt-0522/application-creator/pull/134)・[PR #135](https://github.com/hrt-0522/application-creator/pull/135)・[PR #137](https://github.com/hrt-0522/application-creator/pull/137)・[PR #138](https://github.com/hrt-0522/application-creator/pull/138)・[PR #142](https://github.com/hrt-0522/application-creator/pull/142)・[Issue #113](https://github.com/hrt-0522/application-creator/issues/113)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Application Creator はいずれクラウドで動かす。エンタープライズ水準の観測が要る（人の方針、2026-12-10）。それまでは記録を SQLite のスパンだけに書いていた。

{#decision}
## 決めたこと

約束（バージョンの印・記録の形・評価の記録の 3 つ）を先に型で固め、契約テストで守る。送り方は OpenTelemetry の OTLP にし、Collector でファイルに集める。ランナーとサーバーは OTel の API だけを使い、SDK はプロセスの入口で組み立てる。移るあいだは SQLite のスパンと両方に書く。名前の空間は `app_creator.*`。サーバー・ランナー・役のコンテナを traceparent でつなぎ、トレースは仕事の単位で切る。

{#alternatives}
## 選ばなかったもの

- 自前の形のまま SQLite だけに書く：見る道具や置き場を替えるたびに送る側を直すことになる
- いきなり外の観測のサービスに送る：Mac の上では重く、クラウドに移る前に置き場が決まらない

{#reasons}
## 理由

お手本の Textbook Creator と同じ形にした。標準の送り方にしておけば、置き場や見る道具を替えても送る側を変えずに済む。

{#consequences}
## 影響

- 約束が変わると契約テストが落ちる
- Collector を常に動かす（[ADR 0041](0041-collector-resident-port-14318.md)）
- SLO はこの記録から計算する（[ADR 0039](0039-slo-from-duckdb.md)）
