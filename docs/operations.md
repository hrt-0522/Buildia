---
title: 運用の手順
kicker: APPLICATION CREATOR · 運用の手順
lead: Mac に常駐する Application Creator の配置と、設置・更新・止め方・起こし方、止まったときにすること、リリースとバージョンの決まり。
numbered: true
meta:
  - [関係する文書, '[監視の目標（SLO）](slo.md)・[障害の振り返り](postmortems.md)・[観測の設計](observability.md)']
---

{#about}
## この文書について

Application Creator を動かし続けるための今の手順を表す。コードや動かし方を変えた PR で一緒に直す。何を見て、どうなったら知らせるかは [監視の目標（SLO）](slo.md)、起きた障害の記録は [障害の振り返り](postmortems.md) にある。お手本は Textbook Creator の運用の手順（docs/operations/runbook.md）。

{#rules}
## 決まり

- Mac で動かすもの（Colima・キーチェーン・本物の役・launchd）は、**Mac の受け口**に頼む。接続済みのフォルダ（Mac の Application Creator の写し）の `runs/jobs/<ID>.json` に依頼を置くと、見張りが動かす。人にコマンドを打ってもらわない
- 人に頼むのは、受け口の見張りが止まっているとき、または見張りの最初の設置だけ。頼むコマンドには必ず `> runs/<名前>.log 2>&1` を付け、画面の出力を写してもらわない
- 自動の仕事は止めない（[止めない・再開する](crosscutting.md#never-stop)）。利用枠・メモリ・ディスクの待ちは設計どおりの待ち。モデルを下げて急がせない
- 回り続けているものを見つけたら、すぐ止める（試しなら `runs/jobs/stop/<ID>`、プロダクトなら画面の止めるスイッチ）

{#deployment}
## 配置

すべて 1 台の Mac（MacBook Air M3、メモリ 8GB）の中で動く。コンテナは Colima の VM（CPU 4・メモリ 4GB から始める）の中で動く。

{.label-first}
| もの | どこで動くか | 何をするか | 名前・場所 |
|---|---|---|---|
| 受け口の見張り | Mac（launchd） | 依頼のファイルを拾い、`update`（git pull と uv sync）と `try`（`tools/try_*.py`）を 1 つずつ動かす。2 秒ごとに見る。手が空いていれば 6 時間ごとに、作り直せるキャッシュを片付ける（下の「ディスクが足りない」） | launchd のラベル `dev.application-creator.jobs`。`python -m application_creator.jobs watch` |
| サーバー | Mac（launchd） | 画面と API を出す。fleet の生きている印を見張り、30 秒より古ければ起こし直す。Mac の中（127.0.0.1）にだけ開く | launchd のラベル `dev.application-creator.server`。ふつうは `http://127.0.0.1:8765`（ふさがっていれば 8775 までの次の空き） |
| fleet（ランナー） | Mac（サーバーが別のセッションで起こす） | 登録したプロダクトのグラフをまとめて動かす。push・PR・マージ・リポジトリの作成をする。サーバーを止めても止まらない。置き場所ごとに 1 つだけ（ロック） | `python -m application_creator.runner fleet --root <root> --github`。生きている印は `<root>/fleet.json` |
| 役のコンテナ | Colima の Docker | 1 つの役の 1 つのタスクだけをして捨てられる。同時に全体で 2 つまで。メモリの上限 1.5GB。GitHub の書き込み権限は無い | イメージ `application-creator-agent:<指紋>`。本物の役は、外へ直接出られないネットワーク `application-creator-agents` にだけ入る。作り物の役はネットワークを使わない |
| Collector | Colima の Docker | OTLP を受け、ファイルに書く。受け口は Mac の中（`127.0.0.1:14318`）だけ。役のコンテナからは `http://collector:4318` | コンテナ `application-creator-collector`、ネットワーク `application-creator`（本物の役を動かすときは `application-creator-agents` にもつなぐ）、メモリの上限 256MB、落ちたら Docker が起こし直す |
| 通信を絞るプロキシ | Colima の Docker | 本物の役のコンテナから外へ出る、ただ 1 つの道。Anthropic の API とパッケージの置き場だけを通す（調査役の口は、公開の名前の 443 番ならどこでも）。Mac の側にはポートを開かない | コンテナ `application-creator-egress`（エージェントのイメージ）、ネットワーク `application-creator` と `application-creator-agents`、メモリの上限 64MB、落ちたら Docker が起こし直す |
| 秘密 | Mac のキーチェーン | GitHub の PAT と Claude のトークン。fleet が取り出す | ファイルにも画面にも出さない |

常駐の置き場所（`<root>`）は `~/Private/Tech/Dev/application-creator-home`。Colima がコンテナに見せるのはホームの下だけなので、マウントするもの（作業ツリー・入力・記録）を macOS の一時フォルダ（`/var/folders/…`）に置かない。

作業ツリーは `~/Private/Tech/Dev/application-creator`。2026-12-12 に、前の名前（baton で始まる 2 つのフォルダ）から移した（[ADR 0059](adr/0059-rename-local-folders.md)）。フォルダを移すときは、常駐を止め（`try_service.py --stop`）、`mv` で移し、置き場所の中の絶対の道（取り込んだプロダクトのシンボリックリンク、git の worktree）を新しい道に直し、`uv sync` で venv を作り直し、受け口（`python -m application_creator.jobs install`）と常駐（`try_service.py`）を置き直す。launchd の plist は絶対の道を持つので、置き直さないと古い道を指したままになる。

### 記録とログの置き場

{.label-first}
| 見たいこと | 場所 |
|---|---|
| 受け口の依頼の出力と終わり方 | 写しの `runs/<ID>.log`・`runs/jobs/done/<ID>.json` |
| 受け口の見張りが生きているか | 写しの `runs/jobs/status.json`（`at` が古ければ止まっている）。見張り自身の出力は `runs/jobs/watcher.log` |
| 常駐の設置の結果と画面の URL | 写しの `runs/M8-try/checks.json`（`url`）。失敗したら `runs/M8-try/error.txt` |
| サーバーの出力 | `<root>/server.log` |
| fleet の出力 | `<root>/fleet.log`・`<root>/runner-stdout.log` |
| プロダクトごとの状態と記録 | `<root>/products/<名前>/home/`（`state.db`・`runner.log`・`runs/`） |
| 止めるスイッチ | `<root>/products/<名前>/paused.json` |
| 観測の記録（トレース・メトリクス・ログ） | `<root>/telemetry/{traces,metrics,logs}.jsonl`（100MB で回す。消さない） |
| 設定のバージョンの元の JSON | `<root>/telemetry/configs/<バージョン>.json` |
| 評価の実験の結果 | `<実験の root>/experiments/<ID>/results.json`（点）・`experiment.json`（選んだもの）・`runs/<問題>/<設定>/r<N>/`（手元の origin・ランナーの状態・`accept.log`） |
| 評価の器の確かめ | 写しの `runs/M15-eval/checks.json`。失敗したら `runs/M15-eval/error.txt` |
| SLO の知らせ | `<root>/runs/slo.json`（今の値。fleet が 5 分ごとに書き直す）・`<root>/runs/alerts.jsonl`（鳴り始めと止んだときに 1 行足す） |

{#service}
## 設置・更新・止め方・起こし方

どれも受け口に依頼のファイルを置いて頼む。`<ID>` は重ならない名前にする（例：`20261210-update`）。

{.label-first}
| したいこと | 依頼（`runs/jobs/<ID>.json`） | 確かめ |
|---|---|---|
| 写しを main の最新にする | `{"kind": "update"}` | `runs/jobs/done/<ID>.json` が `finished`。サーバーが常駐していれば起こし直される |
| 常駐を置く・新しいコードで起こし直す | `{"kind": "try", "script": "try_service.py", "args": []}` | `runs/M8-try/checks.json` の `passed` と `url`。サーバーを置き直し、前の fleet を止める。サーバーが新しいコードで fleet を起こし直す |
| 置くだけで、確かめない | `{"kind": "try", "script": "try_service.py", "args": ["--no-check"]}` | 同じ |
| 常駐を止める | `{"kind": "try", "script": "try_service.py", "args": ["--stop"]}` | サーバーを launchd から外し、fleet を止める。次に `try_service.py` を動かすまで起きない |
| 動いている依頼を止める | `runs/jobs/stop/<ID>`（中身は空でよい） | 終わり方が `stopped` |
| プロダクト 1 つだけを止める | 画面の止めるスイッチ（`POST /api/v1/products/<名前>/pause`、戻すのは `resume`） | 一覧に止めていると出る。動いている実行は終わるまで待つ |

### main にマージしたあと

1. 受け口に `update` を頼む
2. 終わったら、`try_service.py` を頼む。サーバーと fleet が新しいコードで起き直す
3. `checks.json` の `passed` を見る。途中だったタスクは、起き直したあとに実行の前のコミットから続きをやり直す（[8.3](basic-design.md#orchestration)）

24 時間以内に新しいコードで動いているかは SLO `fresh_deploy` で測る（[監視の目標](slo.md)）。

### 画面のログインと鍵

画面と API は鍵が要る（[API の設計：鍵](api.md#keys)）。

- `try_service.py` は、画面の鍵がまだ無ければ作り、ログインの URL を `runs/M8-try/login.txt`（本人だけが読める）に書く。ポートが変わったときは、同じ鍵のまま URL のポートだけを書き直す。確かめに使う既存のアプリは、登録されているものから選ぶ（無ければ飛ばす）。fleet が起きるのは最大 15 分待つ（役のイメージを作り直すため）。画面のポートは、動いている自分のサーバーのもの、なければ前に使ったもの（`checks.json` の `url`）を選び、URL がなるべく変わらないようにする。その URL を一度開けば、ブラウザがクッキーで覚える（30 日）
- CLI と MCP の鍵は、画面の「鍵」（`/keys`、admin の操作）で作る・取り消す（[使い方：CLI と MCP から使う](manual.md#cli-mcp)）
- 鍵を無くした・漏れたときは、画面の「鍵」で取り消す。画面の鍵そのものが漏れたとき（画面から自分の鍵は取り消せない）は、受け口で `python -m application_creator.server keys list --root <root>` と `keys revoke` を頼み、もう一度 `try_service.py` を頼む
- 試しの道具（`try_*.py`）は、動く間だけ使う CLI の鍵を作り、終わったら取り消す
- 書き換える操作は `<root>/audit.jsonl` に残る（断ったものも）

### 観測の Collector

- `run`・`feature`・`daemon`・`fleet` に `--telemetry` を付けると、ランナーが Collector のコンテナを起こし（動いていればそのまま）、ランナーと役のコンテナの送り先にする（`adapters/collector.py`）
- サーバーが起こす常駐の fleet には `--telemetry` を付ける。Collector を起こせない（Colima が止まっているなど）ときは、記録を送らずに動き続ける。Mac でのメモリは #139 で測る
- SLO をその場で計算するには `python -m application_creator.runner slo --root <root>`（[監視の目標](slo.md#calc)）
- 止めるときは Colima の Docker で `application-creator-collector` を止める。記録のファイルは残る

### 通信を絞るプロキシ

- 本物の役を動かすランナー（`run`・`feature`・`daemon`・`fleet`）は、動き出すときにプロキシのコンテナを起こす（動いていればそのまま。イメージが変わったら起こし直す）。起こせなければ、本物の役を動かさずに止まる（`adapters/egress.py`）
- 役のコンテナは `application-creator-agents`（internal）にだけ入り、`HTTPS_PROXY=http://egress:3128` で外へ出る。Web を読む道具を持つ調査役だけ `http://egress:3129`。Collector も、このネットワークにつなぐ
- 通した・断ったことは、プロキシのコンテナのログに名前とポートだけ残る（`docker logs application-creator-egress`）。ヘッダーと中身は残さない
- プロダクトが別の置き場（例：`github.com`）を要るときは、fleet の環境変数 `APPLICATION_CREATOR_EGRESS_ALLOW` にカンマ区切りで足す。名前だけ（アドレス・ワイルドカード・ポートは断る）
- Colima の上での確かめは、受け口で `try_egress.py`（`runs/M14-egress/checks.json`）。常駐のプロキシとは別の名前で起こし、終わったら片付ける
- 止めるときは Colima の Docker で `application-creator-egress` を止める。止めたままだと、次に動き出したランナーが起こし直す

### 評価の実験

設定 A と B のどちらが良いかを、問題のセットで比べる（[評価の設計](evaluation.md)）。本番の状態・記録・GitHub には触れない。

- 作り物の役で器を確かめる：受け口に `{"kind": "try", "script": "try_eval.py", "args": []}`。`runs/M15-eval/checks.json` の `ok` を見る。利用枠は使わない
- 手で回す：`python -m application_creator.evaluation run --suite starter@v1 --config baseline --config sloppy --fake --root <実験の root>`。`--repeat N` でくり返し、`--problem <名前>` で問題を絞る
- 本物の役で回す：`--fake` を外す。Colima とキーチェーンの Claude の鍵が要り、利用枠を使う。どの枠で回すかは人が決めてから（#117）。実験の root はホームの下に置く（Colima が見せるのはホームの下だけ）
- 画面に出す：`--telemetry` を付けると Collector に送る。常駐と同じ root（`application-creator-home`）を使えば、評価の画面に設定のバージョンごとの外からの採点が並ぶ
- 問題を直したいとき：版のフォルダは書き換えない。`v<N+1>` を作り、`uv run python tools/lock_suite.py <名前>@v<N+1>` で台帳に足す

### 設定の直しの案を決める

評価の結果から出た案を、人が読んで決める（[評価の設計](evaluation.md#proposals)）。本番の設定が変わるのは、ここで採用したときだけ。

- 案が出るところ：評価の実験の終わり（`run`）。基準は `--baseline`（今の本番と同じ差分の設定。本番がコードのままなら `baseline`）。出し直すのは `python -m application_creator.evaluation propose --experiment <ID> --root <root>`。実験の root は、常駐と同じ root（`application-creator-home`）にする（案を画面に出すため）
- 読む：画面の「評価」の「設定の直しの案」。問題ごとの点の差（緑は良くなった、赤は悪くなった）と、差分の中身を見る。作り物の役の実験の案には印が付く
- 採用する：「採用する」→ 確かめ → 「採用を決める」。`<root>/config/active.json` が変わる。**効くのは fleet が次に起きたとき**なので、受け口で `try_service.py` を頼んで起こし直す。fleet のログ（`<root>/fleet.log`）に「本番の設定：差分 …」と、新しい設定のバージョンが出る
- 見送る：「見送る」→ 確かめ。本番は変わらない
- 戻す：「今の本番の設定」の「1 つ前に戻す」→ 確かめ。戻すのは 1 段だけ。そのあと fleet を起こし直す。さらに前の設定に戻すときは、その設定を基準と比べた実験からやり直す
- 採用できないと言われたら：案の基準が今の本番と違う（ほかの案を採用した、コードが変わった）。今の本番を基準にして実験をやり直す
- 記録：`<root>/config/audit.jsonl`（いつ・どの案・前と後の設定のバージョン）。消さない
- active.json を手で書き換えない。直すときも画面か API で決める

### 取り込んだリポジトリの文書の表

手持ちのリポジトリが、32 本の文書の表の検査を読むだけで通るかを確かめる（[基本設計書 11.8](basic-design.md#improvement)）。

- 受け口に `{"kind": "try", "script": "try_documents.py", "args": ["<clone の場所>"]}`（例：Textbook Creator）。`runs/M16-documents/checks.json` の `ok` と `problems` を見る。リポジトリには何も書かない

### 戻す

main に入った変更で壊れたときは、その PR を戻す PR（`git revert`）を作り、同じ流れ（CI → squash マージ）で入れてから、上の 1〜3 をやり直す。手元だけを前のコミットに戻すことはしない。戻したら、[障害の振り返り](postmortems.md) に書く。

{#trouble}
## 止まったとき・おかしいとき

まず画面（プロダクトの一覧と確認待ち）を見る。画面が開かなければ、下の表の順に確かめる。

{.label-first}
| 起きていること | 見分け方 | すること |
|---|---|---|
| 受け口の見張りが止まっている | `runs/jobs/status.json` の `at` が古い（数分より前）。置いた依頼が `done/` に移らない | 下の「見張りが止まったとき」 |
| 画面に「ログインが要ります」と出る | クッキーが無いか、鍵を取り消した | 上の「画面のログインと鍵」 |
| 画面が開かない | `http://127.0.0.1:<ポート>/api/v1/health` が返らない | `<root>/server.log` の最後を見る。受け口で `try_service.py` を頼んで置き直す |
| fleet が動いていない | 画面の一覧で fleet が動いていない。`<root>/fleet.json` の時刻が古い | サーバーが 30 秒で起こし直す。戻らなければ `<root>/fleet.log`・`runner-stdout.log` の最後を見る |
| 記録が `<root>/telemetry/` に増えない | fleet のログに「Application Creator の Collector ではない」、または `Failed to export` | `lsof -iTCP:14318 -sTCP:LISTEN` で、そのポートにいるものを確かめる。ほかの道具なら、そちらを止めるか別のポートにする |
| 利用枠の上限で待っている | ログに戻る時刻 | 何もしない。戻る時刻に続きから動く |
| メモリかディスクの待ち | ログに待ちの理由 | 待ちが長いなら、下の「ディスクが足りない」 |
| ディスクが足りない | Mac か Colima の VM の空きが 4GB を切り、新しいコンテナを起こさずに待っている。書き込みで `No space left on device`（Errno 28） | ランナーは起きるたびに、古いイメージと 24 時間使っていないビルドのキャッシュを消し、VM の空きを Mac に返す（`adapters/images.py`）。受け口の見張りも、手が空いていれば 6 時間ごとに、名前の無い古い層と 24 時間使っていないビルドのキャッシュを消して VM の空きを Mac に返し、uv のキャッシュを消す（`jobs/housekeeping.py`。結果は `runs/jobs/housekeeping.json`）。uv のキャッシュは、Claude のデスクトップアプリか uv が動いている間は消さず、30 分ごとにまた見る。一度だけ動かすなら受け口で `try_housekeeping.py`（`runs/housekeeping-try.json`）。それでも足りなければ、受け口で `try_cleanup.py` を頼む（ビルドのキャッシュを全部消す。結果は `runs/cleanup.json`）。同じときに、記録も決めた期間で片付ける（実行ごとのログは 60 日など。[ADR 0107](adr/0107-retention.md)）。それ以外の観測の記録とプロダクトの記録は消さない。消すなら先に人に確かめる |
| ディスクのあと Docker が I/O エラーを返し続ける | コンテナを起こせない | 受け口で `try_colima_restart.py` を頼む（同じ設定で Colima を起こし直す。中のイメージとコンテナは消さない。結果は `runs/colima-restart.json`） |
| Colima が無い・動いていない | Docker につながらない。`try_colima_restart.py` が失敗する | Colima を入れる・起こすのは人に頼む（最初の設置と同じ扱い）。頼むコマンドには `> runs/<名前>.log 2>&1` を付ける |
| 同じところを回り続ける | 同じ Issue・PR・CI が何度も動く | 画面の止めるスイッチで止める。試しなら `runs/jobs/stop/<ID>`。原因を Issue にする |
| リポジトリが消えた | GitHub が 404 を返す | fleet がそのプロダクトを止める（止めるスイッチに理由が書かれる）。リポジトリを戻すか、登録を外す |

{#watcher-down}
### 見張りが止まったとき

受け口が止まっていると、依頼で直すことができない。人に、Mac の Application Creator の写しで次を打ってもらう（2026-12-08 はこの手順で戻した）。

```bash
git pull --ff-only origin main > runs/watcher-reinstall.log 2>&1 && uv sync >> runs/watcher-reinstall.log 2>&1 && uv run python -m application_creator.jobs install >> runs/watcher-reinstall.log 2>&1
```

- `install` は、前の見張りを外してから置き直す。古い名前（`dev.baton.jobs`）の見張りが残っていれば外す
- 置き直したら、`runs/jobs/status.json` の `at` が新しくなったことを確かめる
- 止まっていた原因（ディスクなど）を先に直す。ディスクが満杯のままだと、置き直してもまた止まる
- 止まっていた時間が長ければ、[障害の振り返り](postmortems.md) を書く

{#release}
## リリースとバージョン

Application Creator は 1 人・1 台の Mac で使う道具なので、版番号を付けたリリースはしない。main のコミットがそのまま版になる。

{.label-first}
| もの | 決まり |
|---|---|
| main | いつも動く状態に保つ。変更はすべて Issue → ブランチ → PR → CI → squash マージ。main に直接 push しない |
| 変更の記録 | squash マージのコミット（Conventional Commits の題と PR の番号）が、そのまま変更の記録。別の CHANGELOG は持たない |
| Application Creator の版 | `service.version` はコミットの頭 12 桁（`git rev-parse --short=12 HEAD`）。git でなければ配布の版。環境変数 `APPLICATION_CREATOR_VERSION` で上書きできる（`adapters/telemetry.py`）。すべての記録に付く |
| 設定のバージョン | 結果を左右する設定（役の指示・モデル・道具・書いてよい場所・上限・スキル・設計書の種類）を並べた JSON の SHA-256 の頭 12 桁（`app_creator.config.version`）。元の JSON は `<root>/telemetry/configs/` に残す（[約束 1](observability.md#contracts)） |
| 名前の一覧のバージョン | 観測の名前の一覧の版（`core/telemetry.py` の `SCHEMA_VERSION`。今は 1.3.0）。名前を変えたら上げる。契約テストが指紋とバージョンの組を確かめる（[約束 2](observability.md#contracts)） |
| 役のイメージ | Dockerfile とコードから作った指紋のタグ。中身が同じなら作り直さない |
| 届け方 | マージしたら、受け口の `update` → `try_service.py`（[main にマージしたあと](#service)） |

{#open}
## 未決事項と推奨

{.label-first}
| 未決 | 推奨 | 決める時期 |
|---|---|---|
| 常駐の Collector のメモリ | 常駐に `--telemetry` を付けた。Mac で測り、256MB に収まらなければ SDK からファイルに直接書く形に替える | #139 |
| 更新を人の手から外すか | main の更新を見つけたら、受け口が `update` と `try_service.py` を自分で動かす形にする。`fresh_deploy` の結果を見てから決める | M12 の結果を見てから |
| 見張りの止まりに気づく | 見張りの生きている印を SLO で数え、知らせる | [監視の目標](slo.md#open) |

{#sources}
## 出典

- `src/application_creator/jobs/`（受け口の見張りと launchd）、`src/application_creator/server/launchd.py`・`supervisor.py`（サーバーの常駐と fleet の起こし直し）
- `tools/try_service.py`・`try_cleanup.py`・`try_housekeeping.py`・`try_colima_restart.py`
- `src/application_creator/adapters/collector.py`（Collector）
- `src/application_creator/adapters/egress.py`・`agent/egress.py`・`core/egress.py`（通信を絞るプロキシ）、`tools/try_egress.py`
- [#124](https://github.com/hrt-0522/application-creator/issues/124)
