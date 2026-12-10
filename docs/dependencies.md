---
title: 依存とライセンス
kicker: APPLICATION CREATOR · 依存とライセンス
lead: Application Creator が直接使っている部品と、その版の書き方・使い道・ライセンス。版の固定と更新のしかた、脆弱性の検査。
numbered: true
meta:
  - [関係する文書, '[テストの方針](testing.md)・[基本設計書：技術の選定](basic-design.md#stack)・[セキュリティ](security.md)・[制約](constraints.md)']
---

{#about}
## この文書について

直接の依存だけを並べる（依存の依存は並べない）。版の列は、設定のファイルに書いたとおり。実際に入る版は、ロックのファイル（`uv.lock`・`ui/package-lock.json`）が決める。依存を足す・外す PR で一緒に直す。

ライセンスは、入れた部品の情報（Python はパッケージの情報、画面は `ui/node_modules/<名前>/package.json` の `license`）から写した。どれもオープンソースのライセンスで、Application Creator を 1 人で使うのに妨げはない。

{#python-runtime}
## Python：動かすのに要るもの

`pyproject.toml` の `dependencies`。Python は 3.12 以上（`requires-python = ">=3.12"`）。

{.label-first}
| 部品 | 版の書き方 | 使い道 | ライセンス |
|---|---|---|---|
| pydantic | `>=2.14` | 設計物・状態・API の型と検査。JSON Schema の元 | MIT |
| docker | `>=7.2` | 役のコンテナと Collector を起こす・捨てる | Apache-2.0 |
| fastapi | `>=0.163` | サーバー（画面と API）。OpenAPI を作る | MIT |
| uvicorn | `>=0.54` | サーバーを動かす | BSD-3-Clause |
| markdown-it-py | `>=4.0` | md を HTML にする（文書のサイト・画面に出す設計書） | MIT |
| opentelemetry-api | `>=1.46` | トレース・メトリクス・ログを出す | Apache-2.0 |
| opentelemetry-sdk | `>=1.46` | 同上の実装 | Apache-2.0 |
| opentelemetry-exporter-otlp-proto-http | `>=1.46` | 記録を Collector へ送る（OTLP） | Apache-2.0 |
| duckdb | `>=2.0.1` | 観測の記録（JSON Lines）を集計する | MIT |
| claude-agent-sdk | `==0.2.182`（`agent` の追加。コンテナの中だけ） | 本物の役が Claude を呼ぶ。Claude Code の CLI を同梱する | MIT（Claude を使うことは Anthropic の規約に従う。[制約 C-20](constraints.md)） |

作るときだけ使うもの：hatchling（`>=1.33.0`、パッケージを作る。MIT）。

{#python-dev}
## Python：開発と検査に使うもの

`pyproject.toml` の `[dependency-groups]`（`dev` と `docs`）。

{.label-first}
| 部品 | 版の書き方 | 使い道 | ライセンス |
|---|---|---|---|
| ruff | `>=0.17` | 書き方と整形の検査（S 規則はセキュリティ） | MIT |
| mypy | `>=2.4` | 型の検査（strict） | MIT |
| pytest | `>=9.2` | テスト | MIT |
| import-linter | `>=2.16` | 層の import の向きの検査 | BSD-2-Clause |
| actionlint-py | `>=1.7.12` | ワークフローの検査（actionlint） | MIT |
| types-pyyaml | `>=6.0` | PyYAML の型 | Apache-2.0 |
| types-docker | `>=7.2` | docker の型 | Apache-2.0 |
| claude-agent-sdk | `==0.2.182` | 型の検査とテストのため（動かすのはコンテナの中） | MIT |
| httpx | `>=0.28` | API のテストのクライアント | BSD-3-Clause |
| playwright | `>=1.65` | 画面のテスト（Chromium） | Apache-2.0 |
| zizmor | `>=1.32` | ワークフローの穴の検査 | MIT |
| pip-audit | `>=2.10` | Python の依存の脆弱性の検査 | Apache-2.0 |
| schemathesis | `>=4` | API の約束のテスト（OpenAPI から入力を作る） | MIT |
| mdit-py-plugins | `>=0.5`（`docs`） | 文書のサイトの md の書き方（front matter と、見出しや表に付ける印） | MIT |
| pyyaml | `>=6.0`（`docs`） | front matter を読む | MIT |

{#ui}
## 画面（npm）

`ui/package.json`。版は 1 つに固定して書く。Node の版は `ui/.nvmrc`（22）。

{.label-first}
| 部品 | 版の書き方 | 使い道 | ライセンス |
|---|---|---|---|
| react | `19.3.1` | 画面 | MIT |
| react-dom | `19.3.1` | 画面をブラウザに出す | MIT |
| @stoplight/spectral-cli | `6.17.1`（開発） | API の約束の書き方の検査 | Apache-2.0 |
| @tailwindcss/vite | `4.3.5`（開発） | Tailwind を Vite で使う | MIT |
| tailwindcss | `4.3.5`（開発） | 画面の見た目 | MIT |
| @types/react | `19.3.0`（開発） | React の型 | MIT |
| @types/react-dom | `19.3.0`（開発） | React DOM の型 | MIT |
| @vitejs/plugin-react | `6.3.0`（開発） | React を Vite で使う | MIT |
| typescript | `7.0.2`（開発） | 型の検査 | Apache-2.0 |
| vite | `8.3.8`（開発） | 画面を作る（`src/application_creator/server/static/` に書き出す） | MIT |
| vitest | `5.1.0`（開発） | 画面の部品のテスト | MIT |

画面に入るのは react と react-dom だけ。ほかは作るときと検査のときだけ使う。

{#images}
## コンテナのイメージ

{.label-first}
| イメージ | 固定のしかた | 使い道 | ライセンス |
|---|---|---|---|
| `otel/opentelemetry-collector-contrib` | `0.166.0` とダイジェスト（`src/application_creator/adapters/collector.py` の `IMAGE`） | 観測の記録を受けてファイルに書く | Apache-2.0 |
| `tufin/oasdiff` | ダイジェスト（`.github/workflows/ci.yml`） | CI で API の壊す変更を見つける | Apache-2.0 |
| `ghcr.io/gitleaks/gitleaks` | ダイジェスト（`.github/workflows/ci.yml`） | CI で秘密が入っていないかを見る | MIT |
| `python:3.12-slim` | ダイジェストで固定（`images/agent/Dockerfile`） | 役のコンテナの土台。中の Python の部品は `uv.lock` から書き出した版を入れる | Python（PSF）と Debian の各部品のライセンス |
| AWS Emulator | LTS の `1.0.1172-1` に固定し、`.deb` を SHA-256 で確かめる（`images/agent/Dockerfile`） | E2E で AWS の代わり | ソースは CC0-1.0、同梱の `vendor/` は Apache-2.0（公式の文書。`.deb` の中は `THIRD_PARTY_LICENSES` だけ） |

{#actions}
## GitHub Actions

`.github/workflows/ci.yml` で、コミットの SHA で固定する（タグは書き換えられることがあるため）。横に版をコメントで書く。

{.label-first}
| アクション | 版 | 使い道 | ライセンス |
|---|---|---|---|
| actions/checkout | v7.0.1 | リポジトリを取り出す | MIT |
| astral-sh/setup-uv | v10.3.3 | uv と Python 3.12 を入れる | MIT |
| actions/setup-node | v7.1.0 | Node を入れる（`ui/.nvmrc`） | MIT |

{#updates}
## 版の固定と更新

- **Python**：`uv.lock` が、依存の依存まで版を決める。CI は `uv sync --locked` で、ロックどおりに入れる（ロックが古ければ落ちる）
- **画面**：`ui/package-lock.json` が版を決める。CI は `npm ci` で、ロックどおりに入れる
- **イメージと Actions**：ダイジェストか SHA で固定する。上げるときは版とダイジェストの両方を変える
- **更新**：Dependabot（`.github/dependabot.yml`）が PR を出す。uv と npm と役の土台のイメージ（docker）は毎週、GitHub Actions は毎月。出てから 7 日待つ（`cooldown`）。種類ごとに 1 つの PR にまとめる
- **AWS Emulator**：Dependabot は追えない。セキュリティの直しは最新版にしか出ないので、版の一覧（`LTS/versions.json`）を見て、`images/agent/Dockerfile` の版と 2 つの SHA-256 を一緒に上げる
- 画面の依存を上げる PR は、書き出した画面（`src/application_creator/server/static`）の作り直しが要る。CI が食い違いで落とすので、作り直してから入れる

{#audit}
## 脆弱性の検査

CI の `security` のジョブで、PR と main への push のたびに動かす。週に 1 回（月曜）も動かす。どれもオープンソースの道具。

{.label-first}
| 道具 | 見るもの |
|---|---|
| pip-audit | `uv.lock` のすべての Python の依存（`uv export` で書き出して調べる。`--strict`） |
| npm audit | 画面に入る依存（`--omit=dev`）。重さが high 以上で落とす |
| zizmor | ワークフローの穴（テンプレートの注入・広すぎる権限・版を固定しない参照など） |
| gitleaks | 履歴のすべてのコミットに秘密が入っていないか |
| ruff の S 規則 | コードの危ない書き方（bandit の規則）。これだけは `check` のジョブで動かす |
