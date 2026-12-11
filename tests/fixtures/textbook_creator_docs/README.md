<!-- Textbook Creator（https://github.com/hrt-0522/textbook-creator、MIT License、同じ持ち主）の docs/README.md から、
32 本の文書の表だけを写したもの（コミット d1aa5c8、2026-12-10）。文書の表の検査が読めることを確かめる。 -->

# 開発の文書

## 揃える文書（目次）

| 区分 | 文書 | 書くこと | 型 | 場所 |
| --- | --- | --- | --- | --- |
| 製品と要件 | 製品の目的 | 何を作り、何をやらないか | arc42 1 節 | [product/vision.md](product/vision.md) |
| 製品と要件 | 利用者と関係者 | 誰が、どんな場面で使い、何を期待するか | arc42 1 節・29148 | [product/stakeholders.md](product/stakeholders.md) |
| 製品と要件 | 機能の要件 | できることの全部。API の操作と対応させる | 29148 | [product/requirements.md](product/requirements.md) |
| 製品と要件 | 品質の要件 | 品質特性ごとの目標と、確かめ方の場面 | arc42 10 節・ISO/IEC 25010 | [product/quality.md](product/quality.md) |
| 製品と要件 | 制約 | 規約・サブスク・動く OS・外部サービスなど、選べないこと | arc42 2 節 | [product/constraints.md](product/constraints.md) |
| 製品と要件 | ロードマップ | 時点の見通し | ― | [product/roadmap/](product/roadmap/README.md) |
| アーキテクチャ | 文脈と範囲 | 外とのつながり（Claude・GitHub・Cloudflare・Tailscale・Web の取得など） | arc42 3 節 | [architecture/context.md](architecture/context.md) |
| アーキテクチャ | 解決の方針 | 全体の考え方を 1 枚で | arc42 4 節 | [architecture/solution-strategy.md](architecture/solution-strategy.md) |
| アーキテクチャ | 構成要素 | 層・モジュールと、層をまたぐ約束 | arc42 5 節 | [architecture/layers.md](architecture/layers.md)・[architecture/folders.md](architecture/folders.md)・[architecture/contracts.md](architecture/contracts.md)・[architecture/migration.md](architecture/migration.md)・[design/workflow-engine.md](design/workflow-engine.md) |
| アーキテクチャ | 実行時の振る舞い | 主な場面での動き | arc42 6 節 | [design/overview.md](design/overview.md)・[design/phases/](design/phases/requirements.md)・[design/chat.md](design/chat.md)・[design/decision-ledger.md](design/decision-ledger.md)・[design/link-visits.md](design/link-visits.md)・[design/book-site.md](design/book-site.md)・[site/detailed-design.html](site/detailed-design.html) |
| アーキテクチャ | 配置 | どこで何が動くか（今の Mac と、将来の EC2） | arc42 7 節 | [architecture/deployment.md](architecture/deployment.md) |
| アーキテクチャ | 横断の考え方 | ログイン・閉じ込め・誤りの扱い・止めない・モデルの選び方 | arc42 8 節 | [architecture/crosscutting.md](architecture/crosscutting.md)（詳しくは [design/never-stop.md](design/never-stop.md)・[design/human-interaction.md](design/human-interaction.md)・[design/models.md](design/models.md) など） |
| アーキテクチャ | 決定の記録 | なぜそう決めたかと、どう変わってきたか | arc42 9 節 | [adr/](adr/README.md)・[history.md](history.md) |
| アーキテクチャ | リスクと技術的負債 | 分かっている問題と借り | arc42 11 節 | [architecture/risks.md](architecture/risks.md) |
| アーキテクチャ | 用語集 | 道具の言葉（周・試行・関門・台帳・修正項目など） | arc42 12 節 | [architecture/glossary.md](architecture/glossary.md) |
| 詳細設計 | データの形 | books/ と runs/ のファイルの形・バージョン・残す期間 | ― | [design/data.md](design/data.md) |
| 詳細設計 | API | 資源と操作、誤りの形 | OpenAPI | [design/api.md](design/api.md)・[api/openapi.json](../api/openapi.json)・[site/api-reference.html](site/api-reference.html) |
| 詳細設計 | 入口ごと | 画面・デスクトップ・モバイル・CLI・MCP | ― | [design/clients/](design/clients/README.md) |
| 詳細設計 | 画面 | 画面と操作 | ― | [design/ui.md](design/ui.md) |
| 詳細設計 | 観測の設計 | トレース・メトリクス・ログの出し方と置き場 | OpenTelemetry | [design/observability.md](design/observability.md) |
| 詳細設計 | 評価の設計 | ループの中の関門と、外からの採点 | ― | [design/evaluation.md](design/evaluation.md) |
| 詳細設計 | セキュリティ | 脅威・鍵と秘密・閉じ込め・外からの入口 | 脅威モデル | [design/security.md](design/security.md) |
| 品質の確かめ | テストの方針 | テストの種類の使い分けと、CI で回すもの | ― | [development/testing.md](development/testing.md) |
| 運用 | 運用の手順 | 起動・更新・控え・公開・止まったときの対応 | 手順書 | [operations/runbook.md](operations/runbook.md) |
| 運用 | 監視の目標 | 何を見て、どうなったら知らせるか | SLO | [operations/slo.md](operations/slo.md) |
| 運用 | 障害の振り返り | 起きたこと・原因・直したこと | ポストモーテム | [operations/incidents/](operations/incidents/README.md) |
| 運用 | リリースとバージョン | バージョンの付け方と変更の記録 | ― | [development/releases.md](development/releases.md) |
| 利用者向け | 使い方 | アプリに同梱する手引き | ― | [src/textbook_creator/manual/](../src/textbook_creator/manual/index.md) |
| 利用者向け | README | 入れ方・動かし方 | ― | [README.md](../README.md) |
| 開発 | 開発の決まり | Issue・ブランチ・コミット・PR | ― | [development/contributing.md](development/contributing.md) |
| 開発 | 文書の決まり | 鮮度の分け方と、この目次 | ― | [README.md](README.md) |
| 開発 | 依存とライセンス | 使っている部品とライセンス | ― | [development/dependencies.md](development/dependencies.md) |

