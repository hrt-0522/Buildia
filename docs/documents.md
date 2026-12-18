---
title: 文書の一覧
kicker: DOCUMENTS
lead: Buildia の文書を、32 本の標準の型でそろえる。どの文書も「ある」「まだ」「要らない」のどれかを書き、テストが確かめる。
numbered: false
---

{#rules}
## 決まり

型は Textbook Creator と同じ。arc42 の 12 節に、品質（ISO/IEC 25010）・要件（ISO/IEC/IEEE 29148）・運用と守りの文書・観測と評価とデータの設計を足したもの。Buildia が作るプロダクトにも、同じ表を持ち込む（M10、#112）。

「場所」の列には、次のどれかを必ず書く。書き忘れと「要らないと決めたもの」を区別するため。

- ある：文書へのリンク
- まだ：`まだ：#Issue の番号`。足りない部分がある文書は、リンクと「まだ」を両方書く
- 要らない：`要らない：理由`

表の形と抜けは `tests/test_documents.py` が確かめる（一覧と検査は `src/buildia/core/doc_catalog.py`）。

文書は「いつ古くなるか」で分けて置く。

{.label-first}
| 種類 | 置き場所 | いつ直すか |
|---|---|---|
| 今を表す | `docs/*.md` | コードを変えた PR で一緒に直し、いつも最新にする。CI の「文書の鮮度」が確かめる（`tools/check_docs_freshness.py`。直さなくてよいときは PR の本文に `文書の変更なし：<理由>`） |
| 記録 | 設計判断の記録（ADR、`docs/adr/`）、基本設計書の「決めたこと」、障害の振り返り | 書き足すだけ。設計の判断をしたら、その PR で ADR を 1 枚足す。決めたことが変わったら新しい 1 枚（行）を足し、前のものは残す（[ADR 0058](adr/0058-adr-for-every-decision.md)） |
| 時点の見通し | ロードマップ（日付の付いたもの） | あとから書き換えない。新しい見通しは新しく書く |
| 進み具合 | GitHub の Issue（ラベル `段`・`後回し`） | 残っていることは Issue だけで持つ |

{#table}
## 表

| 区分 | 文書 | 書くこと | 型 | 場所 |
| --- | --- | --- | --- | --- |
| 製品と要件 | 製品の目的 | 何を作り、何をやらないか | arc42 1 節 | [共通ポータルの要件案](requirements.md)・[追加要件](requirements.md#portal-rules)・[持ち時間の受入条件](requirements.md#native-flow)・[開発基盤の目的・範囲](requirements.md#purpose) |
| 製品と要件 | 利用者と関係者 | 誰が、どんな場面で使い、何を期待するか | arc42 1 節・29148 | [利用者と関係者](stakeholders.md)・[要件定義書：人の関わり方](requirements.md#human) |
| 製品と要件 | 機能の要件 | できることの全部。番号を付け、API の操作と対応させる | 29148 | [要件定義書](requirements.md)・[機能の要件の番号](requirements.md#fr) |
| 製品と要件 | 品質の要件 | 品質特性ごとの目標と、確かめ方の場面 | arc42 10 節・ISO/IEC 25010 | [品質の要件](quality.md) |
| 製品と要件 | 制約 | 規約・お金・動く環境・外のサービスなど、選べないこと | arc42 2 節 | [制約](constraints.md)・[要件定義書：実行環境](requirements.md#runtime) |
| 製品と要件 | ロードマップ | 時点の見通し | ― | [観測と評価の基盤 設計とロードマップ（2026-12-10）](https://claude.ai/artifact/9UdDiRjV4jyDzGTxotTCNi)・[実装計画](https://github.com/hrt-0522/buildia/blob/main/notes/plan.md) |
| アーキテクチャ | 文脈と範囲 | 外とのつながり | arc42 3 節 | [基本設計書：全体の構成](basic-design.md#overview) |
| アーキテクチャ | 解決の方針 | 全体の考え方を 1 枚で | arc42 4 節 | [共通ポータルの基本設計](basic-design.md#portal)・[ネイティブ版の制作](basic-design.md#native-flow)・[開発基盤の基本設計](basic-design.md#about)・[全体の構成](basic-design.md#overview) |
| アーキテクチャ | 構成要素 | 層・モジュールと、層をまたぐ約束 | arc42 5 節 | [基本設計書：全体の構成](basic-design.md#overview)・[層の約束（import-linter）](https://github.com/hrt-0522/buildia/blob/main/pyproject.toml) |
| アーキテクチャ | 実行時の振る舞い | 主な場面での動き | arc42 6 節 | [基本設計書：フェーズのグラフ](basic-design.md#graph)・[オーケストレーション](basic-design.md#orchestration) |
| アーキテクチャ | 配置 | どこで何が動くか | arc42 7 節 | [基本設計書：データの置き場所](basic-design.md#data)・[サンドボックス](basic-design.md#sandbox)・[運用の手順：配置](operations.md#deployment) |
| アーキテクチャ | 横断の考え方 | 秘密・閉じ込め・誤りの扱い・止めない・記録など | arc42 8 節 | [横断の考え方](crosscutting.md)・[憲章（作るプロダクトの共通の約束）](charter.md) |
| アーキテクチャ | 決定の記録 | なぜそう決めたかと、どう変わってきたか | arc42 9 節 | [設計判断の記録（ADR）](adr/README.md)・[基本設計書：決めたこと](basic-design.md#decisions) |
| アーキテクチャ | リスクと技術的負債 | 分かっている問題と借り。行ごとに Issue か受け入れる理由 | arc42 11 節 | [基本設計書：リスクと先に確かめること](basic-design.md#risks)・[後回しの Issue](https://github.com/hrt-0522/buildia/issues?q=label%3A%E5%BE%8C%E5%9B%9E%E3%81%97) |
| アーキテクチャ | 用語集 | そのアプリの言葉 | arc42 12 節 | [用語集](glossary.md) |
| 詳細設計 | データの形 | 保存するものの形・バージョン・残す期間 | ― | [基本設計書：扱う単位とデータの置き場所](basic-design.md#data)・[JSON Schema](https://github.com/hrt-0522/buildia/tree/main/schemas)（[海賊の1問](basic-design.md#portal)の配布形式は `pirate-puzzle.schema.json`。Pydantic の型から `uv run python tools/build_schemas.py` で生成する。クラウドのセッションに渡す指示書と結果は `cloud-task`・`cloud-result`、[基本設計書 9.5](basic-design.md#sandbox)） |
| 詳細設計 | API | 資源と操作、誤りの形 | OpenAPI | [API の設計](api.md) |
| 詳細設計 | 入口ごと | 画面・CLI・MCP など入口ごとの設計 | ― | [API の設計：入口ごと](api.md#entries) |
| 詳細設計 | 画面 | 画面と操作 | ― | [基本設計書：可視化の画面](basic-design.md#observability) |
| 詳細設計 | 観測の設計 | トレース・メトリクス・ログの出し方と置き場 | OpenTelemetry | [観測の設計](observability.md) |
| 詳細設計 | 評価の設計 | ループの中の関門と、外からの採点 | ― | [基本設計書：品質ゲート](basic-design.md#gates)・[評価の設計](evaluation.md) |
| 詳細設計 | セキュリティ | 守るもの・入口・脅威・手当て・残るリスク | 脅威モデル | [セキュリティ](security.md)・[基本設計書：サンドボックス](basic-design.md#sandbox)・[GitHub の権限](basic-design.md#github) |
| 品質の確かめ | テストの方針 | テストの種類の使い分けと、CI で回すもの | ― | [テストの方針](testing.md)・[基本設計書：CI](basic-design.md#ci) |
| 運用 | 運用の手順 | 起動・更新・止まったときの対応 | 手順書 | [運用の手順](operations.md) |
| 運用 | 監視の目標 | 何を見て、どうなったら知らせるか | SLO | [監視の目標（SLO）](slo.md) |
| 運用 | 障害の振り返り | 起きたこと・原因・直したこと | ポストモーテム | [障害の振り返り](postmortems.md) |
| 運用 | リリースとバージョン | バージョンの付け方と変更の記録 | ― | [運用の手順：リリースとバージョン](operations.md#release) |
| 利用者向け | 使い方 | 利用者向けの手引き | ― | [使い方](manual.md) |
| 利用者向け | README | 入れ方・動かし方 | ― | [README](https://github.com/hrt-0522/buildia/blob/main/README.md) |
| 開発 | 開発の決まり | Issue・ブランチ・コミット・PR | ― | [CLAUDE.md](https://github.com/hrt-0522/buildia/blob/main/CLAUDE.md) |
| 開発 | 文書の決まり | 鮮度の分け方と、この表 | ― | [この文書](documents.md)・[md の書き方（tools/build_docs.py）](https://github.com/hrt-0522/buildia/blob/main/tools/build_docs.py) |
| 開発 | 依存とライセンス | 使っている部品とライセンス | ― | [依存とライセンス](dependencies.md) |
