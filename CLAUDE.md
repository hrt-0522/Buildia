# Buildia（AI 向けの入口）

毎回、開発の開始時と終了・中断・交代時に [共通の申し送り手順](docs/handoff/README.md) に従う。

人が決めた新機能を、要求定義から main へのマージまで、AI エージェントの自律的なループで実装し続けるオーケストレーションシステム。

## 最初に読むもの

| もの | 場所 | 読み手 |
|---|---|---|
| 現在の優先順 | [プロダクトロードマップ（2026-12-17）](docs/roadmap-2026-12-17.md) | 人と AI |
| [要件定義書](docs/requirements.md) | 共通ポータル（2026-12-18 追加・一部実装）・開発基盤（確定 v1.9、第1〜14節） | 人と AI |
| 基本設計書 | [共通ポータル](docs/basic-design.md#portal)（[海賊の1問の API](docs/basic-design.md#puzzle-api)と親アプリを実装、実機未確認）・[開発基盤](docs/basic-design.md#about)（確定 v1.9） | 人と AI |
| ネイティブ版の制作と持ち時間（1問に限り実装） | [P-25〜36](docs/requirements.md#native-flow)・[設計例](docs/basic-design.md#native-flow)・[ADR 0070](docs/adr/0070-native-creation-flow.md) | 人と AI |
| 文書の一覧（32 本の標準の型） | `docs/documents.md` | 人と AI |
| 実装計画と進み具合 | `notes/plan.md` | AI |
| スパイクの結果 | `notes/spikes.md` | AI |
| 海賊の1問の比較・SmolLM2 の隔離起動と画面試験（開発用、通常の検査では取得しない） | [ルールと推論の比較](notes/puzzle-benchmark.md) | AI |

作業を始める前に、GitHub の Issue（ラベル `段`）で、今どの段が開いているかを確かめる。段と Issue の対応は `notes/plan.md` の「進み具合」にある。

## 文書の約束

- **人と AI が読む文書は md が正本**（`docs/*.md`）。人が読む HTML（`docs/site/`）は `uv run python tools/build_docs.py` で作る。HTML を手で直さない。md を直したら必ず作り直して一緒にコミットする（`--check` で確かめられる）
- md の書き方の約束（`{#id}`、`{.class}`、図と流れの書き方）は `tools/build_docs.py` の先頭にある。図の SVG は `docs/diagrams/`、CSS は `docs/assets/docs.css`。ページを足したら `tools/build_docs.py` の `PAGES` に足す
- **AI が読むだけの文書は md だけ**（`notes/`、`docs/handoff/`、`AGENTS.md`、このファイル）。HTML は作らない
- **プログラムが検査するものは JSON**（JSON Schema 付き）。JSON Schema は `schemas/` に、pydantic のモデルから `tools/build_schemas.py` で作る。人に見せるときは JSON から HTML を作る
- 人に見せる文書は平易な日本語で、1 文を短く
- **設計の判断は ADR に残す**：設計の判断（作りの選択、前の選択の置き換え、人が決めた方針）をしたら、その判断を入れる PR で `docs/adr/NNNN-<名前>.md` を 1 枚足し、`docs/adr/README.md` の一覧に 1 行足す。見出しは 背景・決めたこと・選ばなかったもの・理由・影響。書いたら消さず、変えるときは新しい 1 枚を足して古い方を superseded にする（形は `tests/test_adr.py`）。番号 0001〜0099 は続き番号、0100 から先は画面・CLI・MCP の作業の分。人はあとで ADR をまとめて読む
- **文書の鮮度**：コードを変えた PR は、対応する文書も同じ PR で直す（構成 → `docs/basic-design.md`、振る舞い → `docs/*.md`、開発の決まり → このファイルか `docs/documents.md`）。CI が `tools/check_docs_freshness.py` で確かめる。直さなくてよいときは PR の本文に `文書の変更なし：<理由>` を 1 行書く

## 絶対に守ること（要件定義書より）

- 1 エージェント = 1 タスク
- 合否はエージェントに判断させない。CI とプログラムが決める
- 推論が要る処理だけをエージェントに、決まった手順はプログラムに
- エージェントのコンテナに GitHub の書き込み権限と本物の AWS の認証情報を渡さない

## 開発の約束

- 進め方：Issue → ブランチ → テストを書いて落ちることを確かめる → 実装 → 手元で検査 → PR（`Closes #N`）→ CI → squash マージ。main に直接 push しない
- テストを先に書く（約束）。完了の条件をテストにし、実装の前に落ちることを確かめる。コミットは分けなくてよい。PR の説明に「先に落ちたこと」を書く
- この約束は Buildia 自身にも、Buildia が作るプロダクトにも当てはめる（要件定義書 5・7 節）
- 後の段に回すことは、回すと決めたその場で Issue にする（ラベル `後回し`）。本文に、理由・完了の条件・回した先の段を書き、回した先の段の Issue にもコメントでつなぐ。段の Issue は、回されてきた Issue を片付けてから閉じる。PR の説明に書くだけで終わらせない
- コミットのメールアドレスは匿名にする（公開に備える。ADR 0063）。人は `77101897+hrt-0522@users.noreply.github.com`、Claude は `noreply@anthropic.com`。Buildia が作らせるプロダクトのコミットは、決まった名前（`buildia@localhost`・`runner@buildia.invalid`）で、人のアドレスは入らない。CI が PR のコミットを `tools/check_commit_emails.py` で確かめる（作者と記録者のどちらも、`*@users.noreply.github.com`・`noreply@github.com`・`noreply@anthropic.com` のどれか）
- ブランチ名は Conventional Branch（`feature/…`、`fix/…`、`docs/…`、`chore/…`）、コミットと PR のタイトルは Conventional Commits
- 動かす Mac は MacBook Air（M3、メモリ 8GB）。コンテナは Colima。同時に動かすエージェントは 2 つまで
- 品質を最優先にする。品質を確かめるのに要るなら、利用枠（Claude のプラン）を使ってよい。ただし作り物の役で確かめられることは、先に作り物で確かめる
- Mac で動かすもの（Colima・キーチェーン・本物の役）は、**Mac の受け口**（`python -m buildia.jobs`、launchd で常駐）に頼む。接続済みのフォルダの `runs/jobs/<ID>.json` に依頼を置くと、見張りが動かす。人にコマンドを打ってもらわない
  - 依頼の種類：`{"kind": "update"}`（main の最新にする。git pull と uv sync）、`{"kind": "try", "script": "try_….py", "args": [...]}`（`tools/try_*.py` を動かす）。main にマージしたら、先に update を頼む
  - 動いている依頼を止めるには、`runs/jobs/stop/<ID>`（中身は空でよい）を置く。終わり方は `stopped`。試しが同じところを回り続けたら、すぐ止める
  - 結果は `runs/<ID>.log`（出力）と `runs/jobs/done/<ID>.json`（終わり方）。見張りが生きているかは `runs/jobs/status.json`（`at` が古ければ止まっている）
  - 人に頼むのは、見張りが止まっているとき、または最初の設置（`uv run python -m buildia.jobs install`）だけ。そのときも、頼むコマンドには必ず `> runs/<名前>.log 2>&1` を付ける。人に画面の出力を写してもらわない
- 常駐の Buildia（M8）：置き場所は `~/Private/Tech/Dev/buildia-home`、画面の URL は `runs/M8-try/checks.json` の `url`（空いていれば 8765 から。一度決まったら同じポートを使い続ける）。画面と API は鍵が要る。画面のログインの URL は `try_service.py` が `runs/M8-try/login.txt` に書く（ポートが変わったら同じ鍵のまま書き直す。`docs/operations.md`）。設置と作り直しは受け口で `try_service.py`（main を新しくしたら、update のあとにもう一度動かす。サーバーと fleet が新しいコードで起き直す）。止めるのも `try_service.py --stop`（サーバーを launchd から外し、fleet も止める）。手持ちのリポジトリの取り込みと Issue の確かめ（M9）は `try_adopt.py`（4 つめの引数 `fix` か `feature` で、期待する仕分けも確かめる）。本物の役のコンテナの通信先を絞ること（プロキシ `buildia-egress`、#145）の確かめは `try_egress.py`（`runs/M14-egress/checks.json`）。評価の実験の器（作り物の役、M15）の確かめは `try_eval.py`（`runs/M15-eval/checks.json`。LLM の採点役がすべての実行に点を付けたかも見る）。本物の役での評価の実験（#165、プランの利用枠を使う。人が決めた）は `try_real_eval.py`（置き場所は buildia-home。実験は常駐の画面の「評価」に出る。結果は `runs/M17-real-eval/checks.json`。何時間もかかるので、動いている間は依頼を重ねない）。人の採点は `<root>/experiments/<ID>/ratings.json`（JSON Schema は `schemas/eval-ratings.schema.json`）。手持ちのリポジトリ（例：Textbook Creator）の文書の表の確かめ（M16）は `try_documents.py <clone の場所>`（`runs/M16-documents/checks.json`）。プロダクトの記録は `buildia-home/products/<名前>/home/`。常駐の画面と API の速さは `try_speed.py <名前>`（`runs/M8-speed/<名前>.json`。main を新しくする前と後に測って比べる）。役をクラウドのセッションで動かす試し（M19、#192。プランの利用枠を使う）は `try_cloud.py`（`runs/M19-cloud/checks.json`。起こし方は `cli`・`cli-json`・`fire`。予定タスクの指示を `src/buildia/roles/_cloud_session.md` にしたあとは `fire` は使わない）。ランナーの道具（`CloudSessionExecutor`）で本物の役を 1 回動かす試しは `try_cloud_runner.py`（`runs/M19-cloud/runner.json`）。手元の配達先（Docker と Caddy、M23 #252）に型のひな形を配達して、鍵・道・消すを確かめる試しは `try_delivery.py`（`runs/M23-delivery/checks.json`。利用枠は使わない）。機能を作らせてマージしたら main が配達され URL が開けるかまで確かめるのは `try_feature.py <要求書> --deliver`（#253。配達の置き場所は常駐と同じ buildia-home）
- ディスクの片付け：受け口の見張りが、手が空いていれば 6 時間ごとに作り直せるキャッシュ（Docker の名前の無い層・古いビルドのキャッシュ・uv のキャッシュ）を消す（`jobs/housekeeping.py`）。uv のキャッシュは Claude のデスクトップアプリが動いている間は消さない。イメージと状態の DB には触らない。同じときに記録も期間で片付ける（`jobs/retention.py`、ADR 0107）：実行ごとのログは 60 日、サーバーと fleet のログは 10MB で回して 5 つ、観測の回し終えたファイルは 1 年、`removed/` は 30 日、試しの記録は種類ごとに新しい 3 つ。試しのアプリは `try_service.py` が新しい 3 つを残して `removed/` へ移し、登録に無い試しの GitHub リポジトリ（`baton-trial-service-*`）を消す（ADR 0062）。一度だけ動かすのは `try_housekeeping.py`
- Mac の Colima がコンテナに見せるのはホームの下だけ。マウントするもの（作業ツリー・入力・記録）を macOS の一時フォルダ（`/var/folders/…`）に置かない

## コードの約束

- `src/buildia/` は層に分ける。`core`（ほかに依存しない）、`agent`（コンテナの中。core だけ）、`adapters`（外の世界とのつなぎ。core だけ）、`runner`、`server`（runner と server は互いを import しない）、`evaluation`（評価の実験。runner の上に乗る。runner と server からは import しない）、`client`（入口の客。CLI と MCP。HTTP で API を呼ぶだけで、ほかの層を import しない。ADR 0100）。向きは `pyproject.toml` の import-linter の約束で検査する
- 利用者向けの [パズル API](docs/basic-design.md#puzzle-api) は独立した ASGI アプリ。管理用の型生成や配達には含めない（ADR 0071）。
- 開発基盤の API は `/api/v1` の 1 つ（`docs/api.md`）。答えと送る中身の型は `server/schemas.py`。変えたら `uv run python tools/build_openapi.py` で `api/openapi.json`・画面の型 `ui/src/lib/schema.ts`・客の写し `src/buildia/client/openapi.json` を作り直してコミットする。画面は API の型だけで読み、呼べる道も型（`RootRoute`・`ProductRoute`）で縛る。CLI のコマンドと MCP の道具は操作から作るので、操作を足せば出る（MCP には admin を出さない）。v1 の中では足すだけにする（型を変えたいときは新しい項目を足し、古い項目は deprecated で残す）。壊す変更は CI（oasdiff と `tools/check_api_breaking.py`）が落とす。人が壊すと決めたときだけ、`api/breaking-changes.json` に理由と PR 番号つきの行を足す（その PR の中でだけ効く）
- 画面は `ui/`（React・TypeScript・Vite・Tailwind）。`npm run build` で `src/buildia/server/static/` に書き出し、それもコミットする（Mac では Node なしで動かすため。CI で作り直して食い違いを検査する）。画面のテストは本物のブラウザ（Playwright の Chromium）で、`tests/server/test_screens.py`。無ければ飛ばす（CI では `BUILDIA_REQUIRE_BROWSER=1` で飛ばさない）。ファビコンの正本は `ui/public/favicon.svg`。直したら `uv run python tools/build_favicon.py` で `favicon.ico` と `apple-touch-icon.png` も作り直す（ADR 0105）
- 本番の設定の差分（`<root>/config/active.json`）を書くのは `adapters/proposals.py` の `adopt` と `rollback` だけで、呼ぶのはサーバーの API（人の操作）だけ。ランナーと評価は読むか、案を置くだけ（`tests/test_no_automatic_adoption.py`）
- 評価の問題のセット（`evals/suites/<名前>/v<版>/`）は一度使ったら書き換えない。直すなら新しい版を作り、`uv run python tools/lock_suite.py <名前>@v<版>` で台帳（`evals/suites.lock.json`）に足す。`tests/evaluation/test_suites.py` が書き換えを見つける。中身は作らせるプロダクトのコードなので ruff の対象から外している
- 型（プロファイル、`src/buildia/profiles/<名前>/v<版>/`）も一度使ったら書き換えない。直すなら新しい版を作り、`uv run python tools/lock_profile.py <名前>@v<版>` で台帳（`src/buildia/profiles/profiles.lock.json`）に足す。ひな形（`template/`）は作らせるプロダクトのコードなので ruff と mypy の対象から外し、`tests/core/test_profile_templates.py` がひな形自身の設定で検査する（ADR 0065）
- コンテナを使うテスト（`tests/integration/`）は Docker が要る。無ければ飛ばす（CI では `BUILDIA_REQUIRE_DOCKER=1` で飛ばさない）。TLS を検査するプロキシの内側でイメージを作るときは、`BUILDIA_EXTRA_CA_CERT` に証明書のパスを入れる
- ネイティブ版は [起動と検査](mobile/webview/README.md) に従う。Node 24 で型・WebView・実 API 結合・両 OS の書き出し・npm audit を検査する（ADR 0110）。
- コミットの前に、CI と同じ検査を手元で通す：

```bash
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports && uv run pytest && uv run python tools/build_docs.py --check && uv run python tools/build_schemas.py --check && uv run python tools/build_openapi.py --check && uv run actionlint
(cd ui && npm ci && npm run typecheck && npm test && npm run api-lint && npm run build && git diff --exit-code -- ../src/buildia/server/static)
# セキュリティ（秘密の検査 gitleaks は Docker が要るので CI だけ）
uv run zizmor --offline .github/workflows && uv export --frozen --no-hashes --no-emit-project --all-groups > /tmp/req.txt && uv run pip-audit -r /tmp/req.txt --strict --no-deps --disable-pip && (cd ui && npm audit --omit=dev --audit-level=high)
```
