---
title: テストの方針
kicker: APPLICATION CREATOR · テストの方針
lead: テストを先に書く決まりと、テストの種類の使い分け、CI で回すもの。Application Creator 自身にも、作るプロダクトにも同じ決まりを当てはめる。
numbered: true
meta:
  - [関係する文書, '[基本設計書：CI](basic-design.md#ci)・[品質ゲート](basic-design.md#gates)・[API の設計：テスト](api.md#tests)・[依存とライセンス](dependencies.md)']
---

{#about}
## この文書について

Application Creator のテストの今の決まりを表す。テストの置き場所や CI を変えた PR で一緒に直す。CI の中身の正本は `.github/workflows/ci.yml`。

{#test-first}
## テストを先に書く

- 完了の条件をテストにする。実装の前に動かし、**落ちる**ことを確かめる。落ちないテストは、何も確かめていない
- 進め方は Issue → ブランチ → テストを書いて落ちることを確かめる → 実装 → 手元で検査 → PR → CI → squash マージ
- コミットは分けなくてよい。PR の説明に「先に落ちたこと」（どのテストが、どう落ちたか）を書く
- 合否はエージェントに決めさせない。テストと CI（プログラム）が決める

{#layers}
## テストの種類

テストは `tests/` に、コードの層と同じ分け方で置く。

{.label-first}
| 種類 | 置き場所 | 確かめること | 要るもの |
|---|---|---|---|
| 単体（core） | `tests/core/` | 外に触れない決まり。計画の形・流れ・フィンガープリント・SLO・文書の表など | なし |
| コンテナの中（agent） | `tests/agent/` | 作り物の役・Claude の呼び方の手助け・AWS Emulator の起こし方 | なし |
| 外とのつなぎ（adapters） | `tests/adapters/` | 状態・GitHub・コンテナ・キーチェーン・観測などのつなぎ。外のサービスは作り物に替える | なし |
| ランナー | `tests/runner/` | グラフ・関門・再開・fleet・取り込み・要求定義の対話。作り物の役で動かす | なし |
| Mac の受け口 | `tests/jobs/` | 依頼のファイルの拾い方と、止め方 | なし |
| API | `tests/server/test_*_api.py`・`test_api.py` | API の操作と答え。作り物の置き場所（fake home）に向けて呼ぶ | なし |
| API の決まり | `tests/server/test_api_rules.py` | 一覧の区切り・失敗の形・知らない項目・約束（OpenAPI）・要件の番号との対応 | なし |
| API の約束 | `tests/server/test_contract.py` | Schemathesis が OpenAPI から入力を作り、答えが約束どおりかを確かめる | なし |
| 観測の約束 | `tests/contracts/test_telemetry.py` | 観測の名前の一覧とバージョンの組。約束を変えたら、ここが落ちる | なし |
| 画面 | `tests/server/test_screens.py`・`test_product_screens.py` | 本物のブラウザ（Playwright の Chromium）で画面を開いて操作する | Chromium |
| 画面の部品 | `ui/src/lib/*.test.ts` | 画面の計算（グラフ・時間の並びなど）。Vitest | Node |
| 組み合わせ | `tests/integration/` | 本物のコンテナで役を 1 回動かす。書いてはいけない場所への書き込みが OS の側で止まる。Collector・AWS Emulator・プロダクトのイメージ | Docker |
| 道具と文書 | `tests/test_*.py` | 文書のサイトの作り方・文書の表・文書の鮮度の検査・試しの道具 | なし |

{#skip}
### 道具が無いとき

Docker や Chromium が無い手元では、そのテストを飛ばす。CI では飛ばさずに落とす。

{.label-first}
| 環境変数 | 意味 |
|---|---|
| `APPLICATION_CREATOR_REQUIRE_DOCKER=1` | Docker が無ければ、組み合わせのテストを飛ばさずに落とす（CI で付ける） |
| `APPLICATION_CREATOR_REQUIRE_BROWSER=1` | Chromium が無ければ、画面のテストを飛ばさずに落とす（CI で付ける） |
| `APPLICATION_CREATOR_CHROMIUM` | 使う Chromium の場所。無ければ Playwright が入れたものを使う |
| `APPLICATION_CREATOR_EXTRA_CA_CERT` | TLS を検査するプロキシの内側でイメージを作るときの証明書 |

{#fake-first}
## 作り物の役を先に

- 作り物の役（`src/application_creator/agent/fake.py`）は、Claude を呼ばずに、決まった操作を順に行う。ネットワークは切る
- ランナー・状態・再開・画面・守り（書いてよい場所）は、まず作り物の役で確かめる。利用枠を使わない
- 本物の役（Claude）で確かめるのは、役の中身を確かめるときだけ。Mac の受け口に `tools/try_*.py` を頼んで動かす（[運用の手順](operations.md#rules)）
- 品質を確かめるのに要るなら、利用枠を使ってよい。ただし作り物で確かめられることは、先に作り物で確かめる

{#fixing}
## 直している間

- 直している間は、落ちたテストだけを動かし直す（`uv run pytest --lf`、または落ちたファイルやテストの名前を指す）。全部を毎回は回さない
- 直ったら、最後に CI と同じ検査をすべて手元で通してから PR を出す（[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md) のコマンド）

{#ci}
## CI で回すもの

CI は PR と main への push で動く。セキュリティの検査は週に 1 回も動く（脆弱性のデータベースはコードを変えなくても増えるため）。

{.label-first}
| 検査 | 道具 | いつ |
|---|---|---|
| 書き方・整形 | ruff（`ruff check`・`ruff format --check`。S 規則は bandit の規則） | 毎回 |
| 型 | mypy（strict） | 毎回 |
| import の向き | import-linter（`lint-imports`） | 毎回 |
| テスト | pytest（Docker と Chromium を要るものとして動かす） | 毎回 |
| 画面の型と単体テスト | `npm run typecheck`・`npm test`（Vitest） | 毎回 |
| 画面の書き出しの食い違い | `npm run build` のあと、`src/application_creator/server/static` に差が無いか | 毎回 |
| 文書のサイト | `tools/build_docs.py --check` | 毎回 |
| JSON Schema | `tools/build_schemas.py --check` | 毎回 |
| API の約束 | `tools/build_openapi.py --check`（`api/openapi.json` と画面の型） | 毎回 |
| API の書き方 | Spectral（`npm run api-lint`） | 毎回 |
| API の壊す変更 | oasdiff（向け先の `api/openapi.json` と比べる） | PR だけ |
| 文書の鮮度 | `tools/check_docs_freshness.py` | PR だけ |
| ワークフロー | actionlint | 毎回 |
| ワークフローの穴 | zizmor | 毎回と週に 1 回 |
| 依存の脆弱性 | pip-audit（Python）・npm audit（画面に入るもの） | 毎回と週に 1 回 |
| 秘密 | gitleaks（履歴のすべて） | 毎回と週に 1 回 |

道具の版と固定のしかたは [依存とライセンス](dependencies.md) にある。

{#products}
## 作るプロダクトにも

同じ決まりを、Application Creator が作るプロダクトにも当てはめる（要件定義書 5・7 節）。

- テスト作成役がテストを書き、実装の前に落ちることを確かめる。落ちなければ、関門「テストが先に落ちる」で直させる（[品質ゲート](basic-design.md#gates)）
- 実装役はテストを変えられない（`tests/` は読み取り専用）
- 合否はプロダクトの CI が決める。CI は土台役が基本設計に合わせて書く。単体テスト・lint・型・E2E（AWS Emulator）・依存の脆弱性の検査（[基本設計書：CI](basic-design.md#ci)）
