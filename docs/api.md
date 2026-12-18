---
title: API の設計
kicker: BUILDIA · API の設計
lead: 画面・CLI・これからの MCP が通る、1 つの型付きの API（/api/v1）の決まり。バージョン・型・失敗の形・一覧・入口ごとの鍵・操作の記録・テスト。
numbered: true
meta:
  - [状態, '<span class="badge ok">今</span> /api/v1・型・失敗の形・一覧・約束の検査・鍵・操作の記録・CLI と MCP の入口は済']
  - [関係する文書, '[セキュリティ](security.md)・[要件定義書：機能の要件の番号](requirements.md#fr)・[観測の設計](observability.md)']
---

{#about}
## この文書について

ここでは開発基盤の API を扱う。利用者向けの[海賊パズル API](basic-design.md#puzzle-api) は独立したアプリで、管理用の型や操作一覧には含めない（[ADR 0071](adr/0071-portal-api.md)）。今は決まりを先に書いた段階で、コードは M13（#115）で作っている。コードを変えた PR で一緒に直す。お手本は Textbook Creator の API と入口（docs/design/api.md）。

サーバーがすることは、すべて 1 つの型付きの API（`/api/v1`、OpenAPI）として約束する。入口（画面・CLI・MCP）は、どれもこの API だけを使う。入口の中に判断を置かない。画面でしかできない操作を作らない。画面が呼べる道は OpenAPI から作った型（`ui/src/lib/schema.ts` の `RootRoute`・`ProductRoute`）だけで、無い道は画面の型の検査で落ちる。fetch を呼ぶのは `ui/src/lib/api.ts` だけ（`tests/server/test_ui_uses_only_the_api.py`）。入口の形は[画面設計書](screens.md)。

```text
画面（ブラウザ）        CLI・道具          MCP（これから）
  クッキー               Bearer の鍵        鍵
     \                     |               /
      └──── /api/v1 ── 鍵と範囲を確かめる ── 操作を記録する ─┘
                     |
       サーバー（受け付けて inbox に置く・記録を読む）
                     |
       fleet（ランナー。仕事を動かす。API からは触れない）
```

- サーバーはグラフを動かさない。書き換える操作は、今までどおり依頼を `inbox/` に置き、ランナーが拾う（[全体の構成](basic-design.md#overview)）
- API の操作のスパンと、ランナーの仕事は `traceparent` でつなぐ（[観測の設計](observability.md#traces)）

{#rules}
## 決まり

{.label-first}
| 決まり | 中身 | 見張り | 状態 |
|---|---|---|---|
| 置き場所 | 画面と API の操作は、すべて `/api/v1` の下に移す | テスト | 済（#115） |
| バージョン | v1 の中では足す変更だけ。型を変えたいときは新しい項目を足し、古い項目は deprecated で残す。壊す変更（項目を消す・型を変える・必須を足す）は v2 を作る。例外は、人が決めた壊す変更だけ：`api/breaking-changes.json` に、規則（oasdiff の id）・方法・パス・理由・PR 番号の行を書く。行はその PR の中でだけ効き、マージの後は記録として残す（消さない）。* や前方一致は書けない（JSON Schema は `schemas/api-breaking-changes.schema.json`） | oasdiff（CI で向け先の `api/openapi.json` と比べ、`tools/check_api_breaking.py` が表と照らす） | 済（#115。最初の例外は #149 の鍵の必須化 36 件） |
| 約束の正本 | コード（FastAPI と Pydantic、`server/schemas.py`）が正本。`uv run python tools/build_openapi.py` で `api/openapi.json` と画面の型（`ui/src/lib/schema.ts`）に書き出してコミットする。CI は `--check` で食い違いを落とす | CI | 済（#115） |
| 書き方の検査 | Spectral（`api/spectral.yaml`、ui/ で `npm run api-lint`）：すべての操作に operationId とまとまり（tags）、名前は snake_case、送る中身と答えに型、失敗は problem+json、`x-requirements` に FR の番号、`list_` の操作は cursor と limit を持つ | CI | 済（#115） |
| operation_id | Python の関数の名前（snake_case）。重ねない。CLI のコマンド（`_` を `-` に）と MCP の道具の名前の元（[ADR 0102](https://github.com/hrt-0522/buildia/blob/main/docs/adr/0102-cli-and-mcp-from-operations.md)） | Spectral・テスト | 済（#115） |
| 型 | 送る中身と答えは、全部 Pydantic のモデル。送る中身は知らない項目を断る（`extra="forbid"`） | Spectral・テスト | 済（#115） |
| 失敗 | Problem Details（RFC 9457、`application/problem+json`）に `code` を足す（下の表） | Spectral・テスト | 済（#115） |
| 一覧 | `?cursor=&limit=` で区切り、答えは `{items, next_cursor}`。limit は 1〜200、既定 50。次が無ければ `next_cursor` は null | テスト・Schemathesis | 済（#115） |
| 鍵 | `/api/v1/health` と `/api/v1/session` 以外は、すべて鍵が要る（[鍵](#keys)） | テスト | 済（#115） |
| 記録 | 書き換える操作は、すべて記録する（[操作の記録](#audit)） | テスト | 済（#115） |
| 要件との対応 | どの操作も、満たす要件の番号を `x-requirements` に書く（[要件との対応](#requirements)） | Spectral・テスト | 済（#115） |

### 失敗の形

答えの形は `{type, title, status, detail, instance, code}`。入口は `code` で分け、`detail` を人に見せる。知らない `code` は `internal` と同じに扱う。

{.label-first}
| code | HTTP | いつ |
|---|---|---|
| `validation_failed` | 422・400 | 送る中身が型に合わない。知らない項目がある。JSON として読めない（400） |
| `unauthorized` | 401 | 鍵が無い・違う・取り消された |
| `forbidden` | 403 | 鍵の範囲が足りない。書き込みで Origin が合わない |
| `not_found` | 404 | プロダクトや対話などが無い |
| `method_not_allowed` | 405 | その道に、そのメソッドは無い（`Allow` に使えるメソッドを書く） |
| `conflict` | 409 | 同じ名前のプロダクトがもうある。もう決まった案を決めようとした。案の基準が今の本番の設定と違う。作り物の実験の案を確かめずに採用しようとした。戻すものが無い |
| `internal` | 500 | サーバーの失敗。中身（例外の文）は返さず、記録に残す |

{#paths}
### 道の形

{.label-first}
| まとまり（tags） | 道 | 中身 |
|---|---|---|
| service | `GET /api/v1/health`・`GET /api/v1/fleet` | 生きているか（health は置き場所の印だけを返し、パスは出さない）、作っている途中のアプリ |
| products | `/api/v1/products`・`/api/v1/adoptions`・`/api/v1/products/{product}`（`pause`・`resume`・`settings`） | アプリの一覧・作る・取り込む・止める・設定（題・Dependabot の PR を扱うか・1 日の上限）を読む・変える。`GET /api/v1/delivery` は配達したアプリの URL と鍵、入口の合鍵、MCP の 1 行（鍵を含むので `operate` が要る。#254） |
| state | `/api/v1/products/{product}/overview`・`runs`・`log`・`events` | 概要（今の状態）・実行・ランナーのログ・変わったことの知らせ（Server-Sent Events） |
| work | `…/tasks`・`waiting`・`failures`・`features`・`improvements` | タスク・確認待ち・失敗・機能・改善項目 |
| interviews | `…/interviews` | 要求定義の対話 |
| observe | `…/traces`・`metrics/roles`・`metrics/tasks`・`quality`・`evaluation`、`/api/v1/experiments`・`/api/v1/experiments/{experiment_id}/ratings` | トレース・メトリクス・品質と費用・評価。評価の実験の一覧と、人の採点（下の表） |
| keys | `GET /api/v1/keys`・`POST /api/v1/keys`・`DELETE /api/v1/keys/{key_id}` | 入口ごとの鍵を並べる・作る・取り消す（admin。[鍵](#keys)） |
| config | `GET /api/v1/proposals`・`GET /api/v1/proposals/{id}`・`POST …/{id}/adopt`・`POST …/{id}/reject`・`GET /api/v1/config`・`POST /api/v1/config/rollback` | 設定の直しの案を読む・採用する・見送る、今の本番の設定を読む・1 つ前に戻す（[評価の設計](evaluation.md#proposals)）。プロダクトを問わない |

評価の実験はプロダクトを問わないので、プロダクトの下に置かない（[評価の設計](evaluation.md#judge)）。

{.label-first}
| 操作 | 道 | 中身 |
|---|---|---|
| `list_experiments` | `GET /api/v1/experiments` | 終わった実験（新しい順）と、回ごとの機械の点・LLM の点・人の点 |
| `list_experiment_ratings` | `GET /api/v1/experiments/{experiment_id}/ratings` | 人が付けた点。実験が無ければ 404 |
| `rate_experiment_run` | `POST /api/v1/experiments/{experiment_id}/ratings` | 回 1 つに人が点を付ける（1〜5 の外は 422）。同じ回は置き換える。実験か回が無ければ 404 |

- 評価（`…/evaluation`）の答えには、LLM の点と人の点の合い方（`judge_agreement`）も入る
- 約束は `GET /api/v1/openapi.json`、読める説明は `/api/v1/docs`
- 画面は `/`（アプリの一覧）と `/p/<名前>/…`。API に当たらない GET には画面（index.html）を返す。設計物の HTML は `/p/<名前>/site/…`
- 1 つだけ見る形（`serve --home`）でも API は同じ形で、その置き場所を名前 `local` のアプリとして見せる

{#keys}
## 入口ごとの鍵

鍵は入口ごとに出す。人ごとではない（使うのは本人 1 人。[利用者と関係者](stakeholders.md#scale)）。

{.label-first}
| 範囲 | できること |
|---|---|
| `read` | 読むだけ（一覧・状態・トレース・メトリクス・失敗・確認待ち） |
| `operate` | 仕事を動かす操作。プロダクトを作る・取り込む、要求定義の対話に発言する・始める、止めるスイッチ、プロダクトの設定を変える |
| `admin` | 鍵を並べる・作る・取り消す。本番の設定を変える（案の採用・見送り・巻き戻し） |

- **置き場**：サーバーは鍵の SHA-256 のハッシュだけを `<root>/keys.json` に持つ。1 つの鍵ごとに、名前・入口（`screen`・`cli`・`mcp`）・範囲・作った時刻（`created_at`）・最後に使った時刻（`last_used_at`）
- **作り方**：`python -m buildia.server keys create --entry screen --scope read --scope operate --scope admin`（画面は本人なので、設定の案の採用に要る admin も持つ。`try_service.py` も同じ範囲で作る）。鍵そのものは作ったときに一度だけ出す。Mac で動かすので、受け口（`runs/jobs/`）に頼む。人にコマンドを打ってもらわない（[運用の手順](operations.md#rules)）
- **CLI と道具**：`Authorization: Bearer <鍵>` を付けて送る
- **画面**：ログインの URL（`/login#<鍵>`）を一度だけ開く。`#` の後ろ（フラグメント）はブラウザからサーバーへ送られない。ページがそれを読んで `POST /api/v1/session` に送り、サーバーは HttpOnly・SameSite=Strict のクッキーを返す。以後はクッキーで呼ぶ
- **送り元の確認**：クッキーで来た書き込みは、Origin が自分の画面と同じかを確かめる（合わなければ 403 `forbidden`）
- **本番の設定を変える操作**：案の採用・見送りと巻き戻しは `admin` の範囲を求める（`server/config_api.py` の `ADMIN_ONLY`）
- **鍵が要らない操作**：`GET /api/v1/health`（生きているか）、`POST /api/v1/session`（鍵をクッキーに替える）、`DELETE /api/v1/session`（ログアウト）だけ。`GET /api/v1/session` は今の鍵の名前と範囲を返す
- **約束での書き方**：各操作の `x-scope`（read・operate・admin・public）と `security`（bearer か cookie）。Spectral が書き漏れを落とす
- **範囲の足りない鍵**：401（鍵が無い・違う・取り消し）と 403（範囲が足りない）を分ける
- **鍵の操作**：`GET /api/v1/keys`（一覧。鍵そのものとハッシュは出さない）、`POST /api/v1/keys`（作る。鍵そのものは答えに一度だけ入る）、`DELETE /api/v1/keys/{key_id}`（取り消す）。範囲は admin だけ。今使っている鍵は API からは取り消せない（409。入れなくなるため）。受け口の CLI（`python -m buildia.server keys`）でも同じことができる（[ADR 0103](https://github.com/hrt-0522/buildia/blob/main/docs/adr/0103-settings-and-keys-through-the-api.md)）

{#audit}
## 操作の記録

書き換える操作は、すべて記録する。どの鍵が（鍵の名前と入口。鍵そのものは書かない）、いつ、どの操作を（operation_id）、どのプロダクトに、どうなったか（HTTP の状態と `code`）。

- 置き場：`<root>/audit.jsonl`（1 行 1 操作。0600。消さない）。鍵で断った書き込み（401・403）も残す
- 1 行：`at`・`key_id`・`key_name`・`entry`・`operation_id`・`method`・`product`・`status`・`code`
- 同じことを、観測の出来事 `app_creator.api.audit` にも送る（[観測の設計](observability.md#slo-events)）

{#requirements}
## 要件との対応

- 要件の番号は [要件定義書の機能の要件の番号](requirements.md#fr) の `FR-01` … にある
- 各操作は、満たす要件の番号を OpenAPI の `x-requirements` に並べる（例：プロダクトを作る操作は `FR-01`）
- テストが 2 つの向きで確かめる：操作が書いた番号が要件定義書にあること。API で満たす要件が、どれかの操作に書かれていること
- ループの中の動き（要件定義・実装・CI・マージなど）は、API からは「始める・止める・読む」でしか触れない

{#tests}
## テストと見張り

{.label-first}
| 防ぎたい抜け | 止める道具 | どこで |
|---|---|---|
| 型・失敗の形・operation_id・`x-requirements` の書き漏れ | Spectral（`api/spectral.yaml`） | CI |
| `api/openapi.json` がコードとずれている | `tools/build_openapi.py --check` | CI |
| 前のバージョンの呼び出し側を壊す変更 | oasdiff で main の `api/openapi.json` と比べる。表（`api/breaking-changes.json`）にその PR の行が無い壊す変更は落とす | CI |
| 実装が約束どおりの答えを返さない | Schemathesis が OpenAPI から入力を作り、作り物の置き場所（fake home）に向けて動かす（`tests/server/test_contract.py`。終わらない知らせの流れ `stream_events` は外す） | CI |
| 鍵の無い操作が通る | 全部の操作を鍵なしで呼び、401 になることを確かめるテスト | CI |
| 要件と操作の対応がずれる | `x-requirements` と要件定義書の番号を照らすテスト | CI |

{#entries}
## 入口ごと

{.label-first}
| 入口 | 使う人 | 鍵の既定の範囲 | 鍵の置き場 | 状態 |
|---|---|---|---|---|
| 画面 | 本人（ブラウザ） | read・operate | HttpOnly のクッキー（`ac_key`、30 日。https なら Secure） | 済（#115） |
| CLI（`buildia`） | 本人・スクリプト | read・operate | 環境変数 `BUILDIA_KEY` か macOS のキーチェーン | 済（#171。[画面設計書：入口ごと](screens.md#entries)） |
| 試しの道具（`tools/try_*.py`） | 受け口の台本 | 作るときに選ぶ（要るものだけ） | 動く間だけ鍵を作って終わりに取り消す | 済（#115） |
| MCP（`python -m buildia.client.mcp`、stdio） | Claude などのエージェント | read・operate（admin の操作は道具に出さない） | つなぐ側の MCP の設定 | 済（#171。[画面設計書：入口ごと](screens.md#entries)） |
| クラウドで動かす入口 | クラウドで運用する人 | ― | ― | これから（決めていない） |

{#products}
## プロダクトが持つもの

Buildia が作る新しいプロダクトに HTTP の API があれば、同じ考え方の約束を持たせる（M14、[基本設計書 11.6](basic-design.md#improvement)）。言語を問わないので、道具は土台役が選ぶ。

{.label-first}
| 決まり | 中身 |
|---|---|
| 約束の正本 | OpenAPI 3.1 を `api/openapi.json` に置く。コードから書き出せる道具なら、コードから書き出して食い違いを落とす |
| 失敗の形 | Problem Details（RFC 9457、`application/problem+json`）に `code` を足す |
| テスト | 約束のテスト（`project.json` の `contract_command`）で、実装の答え（失敗も）が `api/openapi.json` に合うかを確かめる。PR と main で、ワークフロー `baton-contracts` が動かす |
| API が無いとき | API の約束のテストは要らない。基本設計書にそう書く。`api` の job も何もしない |
| 書き方と壊す変更 | ひな形のワークフロー `baton-contracts` の `api` の job（土台役は変えない）。`api/openapi.json` があるときだけ、Spectral で書き方を、oasdiff で壊す変更（PR の向け先と比べる）を確かめる。道具は Docker のイメージをダイジェストで固定し、ネットワークを切って動かす。言語を問わない（#156） |
| 書き方のルール | `api/spectral.yaml` があればそれ。無ければ Spectral の標準（`spectral:oas` の recommended）で、error だけで落とす。Buildia 自身のルール（operationId・要件の番号・一覧の区切り）は、プロダクトに押し付けない |

設計書のスキル `api`（API 設計書）も、置き場所を `api/openapi.json` にそろえた。

{#future}
## これから

- 鍵をたくさん出すようになったら、鍵を出す役を OpenID Connect に替える。範囲の名前（read・operate・admin）はそのまま使う
- ネットワーク越しの MCP は OAuth 2.1 にする
- 人ごと・プロダクトごとの権限は、使う人が増えたときに決める（[利用者と関係者](stakeholders.md#scale)）
