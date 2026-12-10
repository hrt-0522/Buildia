---
title: 用語集
kicker: APPLICATION CREATOR · 用語集
lead: Application Creator の言葉。文書・コード・画面で同じ意味に使う。
numbered: false
---

{#terms}
## 言葉

{.label-first}
| 言葉 | 意味 | コードや記録での名前 |
|---|---|---|
| プロダクト | Application Creator が作る、または直すアプリ。GitHub のリポジトリ 1 つ | `app_creator.product` |
| 取り込み | 手持ちのリポジトリをプロダクトとして登録すること（[11.3](basic-design.md#improvement)） | `adopt` |
| 要求書 | 人との対話（要求定義）でまとめた、作りたいものの文書 | `request.md` |
| 要件定義書 | 要求書から要件定義役が書く、番号つきの要件とタスク一覧 | `requirements.md`・`tasks.json` |
| 機能 | 1 つの要求書から作る、まとまった変更。`F001` … | `app_creator.feature.id` |
| 改善項目 | 運用のシグナル（Issue）から作る直し。`K001` … | `app_creator.feature.id` |
| タスク | 機能や改善項目を分けた、1 つの PR になる仕事。`F001-T001` … | `app_creator.task.id` |
| 計画 | オーケストレーターが返す、タスクの順番・積み方・並べてよい組 | `plan` |
| 役 | 1 つのことだけをするエージェント。1 回の実行は 1 つのコンテナ（[役](basic-design.md#roles)） | `gen_ai.agent.name` |
| ノード | グラフの 1 段。役の実行のほか、検査・PR・CI・マージなどのプログラムの段もある | スパンの名前 |
| 試行 | タスクを詳細設計から（または実装から）やり直す 1 回。上限がある | `app_creator.attempt` |
| 周 | 1 つの試行の中の「実装 → CI」の 1 回 | ― |
| 関門（品質ゲート） | プログラムか CI が合否を決める検査（[品質ゲート](basic-design.md#gates)） | `app_creator.evaluator.kind=gate` |
| 戻り道 | 実装役が「テストが誤り」と返したとき、テスト作成役に戻すこと | `tests_wrong` |
| 人の確認待ち | 上限や同じ失敗で止まり、人を待つ状態 | `human` |
| フィンガープリント | 失敗 1 つを、種類と正規化した中身のハッシュにしたもの（[11.2](basic-design.md#improvement)） | ― |
| 止めるスイッチ | プロダクトごとに fleet が起こさないようにする印 | `paused.json` |
| ランナー | 計画どおりに役やプログラムの段を動かすプログラム。合否を決める | `runner` |
| fleet | 登録したプロダクトをまとめて動かす常駐のランナー | `fleet.json` |
| 受け口（Mac の受け口） | Mac で動かすもの（Colima・キーチェーン・本物の役）の依頼を拾う常駐 | `application_creator.jobs` |
| 設計書 | プロダクトに 1 組置く 12 種類の設計の文書（[5.3](basic-design.md#graph)） | `docs/design/` |
| 文書の表 | どのアプリにも置く、32 本の標準の文書の一覧（[文書の一覧](documents.md)） | `docs/documents.md` |
| バージョンの印 | 記録に付ける「何の、どのバージョンについてか」（[約束 1](observability.md#contracts)） | `app_creator.*` |
| 設定のバージョン | 結果を左右する設定の JSON の指紋（SHA-256 の頭 12 桁） | `app_creator.config.version` |
| 外からの採点 | ループの外で、隠した受け入れテストなどで結果を採点すること（M15） | `app_creator.evaluator.kind=external` |
| 利用枠 | Claude のプランで使える量。上限の返事が来たら待つ | `app_creator.wait.duration` |
