---
title: 憲章（プロダクトの共通の約束）
kicker: BUILDIA · 憲章
lead: Buildia が作るどのプロダクトも、言語や種類にかかわらず守る約束。約束ごとに、確かめ方を決めてある。
numbered: true
---

{#about}
## この文書について

Buildia は、Web・MCP サーバー・モバイル・デスクトップなど、いろいろな種類のアプリを作る（[ADR 0064](adr/0064-software-factory-charter-profiles-delivery.md)）。種類と言語ごとの作り方は「型（プロファイル）」が決める。この文書は、どの型も守る共通の約束（憲章）を決める。

- 約束の正本は `src/buildia/core/charter.py`。この文書はその説明
- プロダクトには `.baton/charter.md` として置く。どの役もそれを読んで守る
- 合否はエージェントに決めさせない。だから、どの約束にも確かめ方を決める。文章だけの約束は置かない

{#rules}
## 約束

| ID | 約束 | 中身 | 確かめ方 |
|---|---|---|---|
| C1 | 約束が先 | サーバーと客は約束だけでつながる。HTTP は OpenAPI 3.1、MCP は道具の JSON Schema が正本。客の型は約束から作る | 型のコマンド（約束とコードの食い違い・壊す変更の検出） |
| C2 | 層と依存の向き | 層を分け、依存の向きを 1 つに決める。領域のコードは外の世界を知らない | 型のコマンド（import-linter・dependency-cruiser など） |
| C3 | 命名 | 領域の言葉は用語集から。書き方は言語の慣習に合わせる | 型のコマンド（lint の命名の規則） |
| C4 | 失敗の返し方 | HTTP は Problem Details と `code`。MCP は `isError` と理由 | Buildia（約束の検査のワークフローと約束のテスト） |
| C5 | 設定と秘密 | 設定は環境変数。秘密はリポジトリと記録に置かない | 型のコマンド（秘密の検査） |
| C6 | 観測 | OpenTelemetry の約束に従う | Buildia（約束のテスト。[観測の設計](observability.md)） |
| C7 | 画面の使いやすさ | WCAG 2.2 AA。自動の検査を E2E に入れる | 型のコマンド（axe など）。画面の無い型は対象外 |
| C8 | テストが先 | 完了の条件をテストにし、先に落ちることを確かめる。単体と E2E | Buildia（テストが先に落ちる関門） |
| C9 | 書式・lint・型 | 手元と CI で同じ道具・同じ設定。警告を残さない | 型のコマンド |
| C10 | 依存の版 | ロックファイル、actions とイメージの固定、Dependabot | 型のコマンド |

{#profiles}
## 型との関係

型は、自分の `profile.json` の `charter` に、すべての約束の確かめ方を書く。書き方は 3 つ。

- `buildia`：Buildia の関門が確かめる。型は何も足さない
- `command`：型が決めたコマンドで確かめる（例：`uv run lint-imports`）
- `not_applicable`：その型には当てはまらない。理由を書く（画面の無い型の C7、外に約束を出さない型の C1・C4 だけ）

抜けている約束がある型は、テスト（`tests/core/test_profiles.py`）が落とす。
