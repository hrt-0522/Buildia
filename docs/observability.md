---
title: 観測の設計
kicker: APPLICATION CREATOR · 観測の設計
lead: どのエージェントが何をして、どこで時間と利用枠を使い、前より良くなったかを数字で答えるための記録の出し方と置き場。
numbered: true
meta:
  - [状態, '<span class="badge draft">M12 で作っている</span> 「これから」と書いたものはまだ無い']
  - [決めたこと, '[基本設計書 D10](basic-design.md#decisions)']
---

{#about}
## この文書について

観測の基盤の設計を表す。今あるものと、これから作るもの（「これから」と書く）を分けて書き、コードを変えた PR で一緒に直す。お手本は Textbook Creator の観測の設計（docs/design/observability.md）。決めたこと（約束を先に型で固め、送り方を OTLP にする）は [基本設計書 D10](basic-design.md#decisions)。

観測は、次の問いに答えるためにある。

1. 今、どのプロダクトのどの役が動いていて、何を待っているか（状態）
2. このタスクはなぜ落ちたか、どこで時間と利用枠を使ったか（トレース）
3. Application Creator は良くなっているか、悪くなっているか（品質と費用のメトリクス）
4. 設定 A と B のどちらが良いか（評価の基盤が答える。観測はその記録を受けて並べる。M15）

{#now}
## 今あるもの

- ランナーが、OpenTelemetry と同じ形のスパン（`core/trace.py` の `Span`）を、プロダクトごとの状態の SQLite（`spans` の表）に書く。トレースは仕事の単位で切る（[トレースの単位](#traces)）。タスクの試行の根のスパンの下に、ノードの実行（`validate`・`pr`・`ci`・`merge` など）が子になる
- 終わったスパンは、同じ ID・同じ親・同じ時刻で OTLP にも送る（`Runner._put_span`）。バージョンの印（約束 1）を付け、関門の判定（ノードの実行・設計物の形・CI・マージ）を評価の記録（約束 3）として、そのスパンの出来事にする。送り先（`OTEL_EXPORTER_OTLP_ENDPOINT`）が無ければ送らない
- メトリクスは、関門の判定の数・利用枠の待ち時間・マージまでの試行の数を送る
- ランナーのログは、タスクを扱っている間はそのタスクのスパンの ID 付きで OTLP にも送る
- 画面の「トレース」は、SQLite の表を API（`/api/v1/products/<名前>/traces`）で読む。「品質と費用」と「評価」は、Collector のファイルを DuckDB で読む（`…/quality`・`…/evaluation`）
- コンテナの中のエージェントのメッセージは、実行ごとの JSONL に残す（[基本設計書 12.1](basic-design.md#observability)）

- サーバーは、操作のスパンを送り、依頼に `traceparent` を書く（[文脈の引き継ぎ](#traces)）

- `--telemetry` を付けて `run`・`feature`・`daemon`・`fleet` を動かすと、Collector のコンテナを起こし（`adapters/collector.py`）、ランナーの記録をそこへ送る（[集め方と置き場](#store)）
- 本物の役のコンテナには、Claude Code の OTel を Collector へ送る環境変数（`core/telemetry.py` の `agent_env`）と、タスクの印（`OTEL_RESOURCE_ATTRIBUTES`）と `TRACEPARENT` を渡す。中身（プロンプトや出力）を送る設定は入れない。作り物の役には渡さない

足りないところ：トレース・実行の一覧・役ごとの数の画面は、まだ SQLite を読む（[移り方](#migration) の 5）。

{#shape}
## 全体の形（これから）

<!-- figure: diagrams/observability.svg | 観測の全体の形。どれも OTLP で Collector に送るだけ。点線は文脈（traceparent）の引き継ぎ -->

- サーバー・ランナー・役のコンテナは、どれも OTLP で Collector に送るだけ。置き場や見る道具を替えても、送る側は変わらない
- `adapters` 以外が import してよいのは OpenTelemetry の **API** だけ（`tests/test_otel_layers.py` が確かめる）。ランナーが知るのは送る口（`core.telemetry.TelemetrySink`）だけで、SDK と送り先はプロセスの入口（`runner/__main__.py` の `start_telemetry`）が `adapters/telemetry.py` で組み立てて渡す。送り先が無ければ何も送らない口（`NULL_TELEMETRY`）を渡す
- SQLite に書くスパンと同じ ID で送るため、SDK の ID の振り方（IdGenerator）を差し替える。開き直した計画のスパンは、閉じるたびに送るので、同じ ID が何度か届くことがある。読む側（DuckDB）は、スパンの ID ごとに最後のものを使う
- コンテナの中のエージェントは、Agent SDK（Claude Code）が出す OpenTelemetry をそのまま使う。コンテナに渡すのは送り先と `TRACEPARENT` だけで、認証情報は渡さない（[エージェントの原則](requirements.md#principles)のまま）。プロンプトやツールの中身を記録に入れる設定（`OTEL_LOG_USER_PROMPTS` など）は付けない
- エージェントのメッセージの全文（JSONL）は送らない。大きく、プロダクトの中身そのものだから。置き場所をスパンの属性に書く

{#contracts}
## 約束

観測・評価・生成（今のランナー）は、下の 3 つの約束を通してしか話さない。どれも型（pydantic）で書き、バージョンを付け、契約テストで守る（型と名前の一覧は `core/telemetry.py`、契約テストは `tests/contracts/`）。4 つめの約束（成果物を読む API）は M13 の API の設計で決める。

### 約束 1：バージョンの印

どの記録にも、それが「何の、どのバージョンについて」かを付ける。トレースではスパンとリソースの属性、評価では評価の記録の属性になる。

{.label-first}
| 属性 | 中身 |
|---|---|
| `app_creator.product` | プロダクトの名前 |
| `app_creator.feature.id` | 機能（`F001` …）か改善項目（`K001` …） |
| `app_creator.task.id` | タスク（`F001-T001` …） |
| `app_creator.attempt` | 試行の番号（1 から） |
| `app_creator.product.git_sha` | その時点のプロダクトの main のコミット |
| `app_creator.config.version` | 設定のバージョン（下） |
| `service.version` | Application Creator 自身のコミット（リソースの属性） |

**設定のバージョン**：結果を左右する設定を決まった順に並べた JSON の SHA-256 の頭 12 桁。含めるのは、役ごとの指示の文面・モデル・使える道具・書いてよい場所、上限（試行の数・周の数）、スキルの中身、設計書の種類の一覧。何を入れるかは `roles.config_snapshot()` が決める。元の JSON は、ランナーが起きるたびに、バージョンごとに一度だけ `<root>/telemetry/configs/<バージョン>.json` に残す。理由：評価で「どの設定が良いか」を比べるとき、結果を左右するものが 1 つでも抜けると、違う設定を同じバージョンとして比べてしまう。コードの直しは指示の文面と別に効くので、`service.version` は別に持つ。

### 約束 2：記録の形

- 送り方は OTLP（HTTP）。トレース・メトリクス・ログの 3 種類
- 名前は、OpenTelemetry の規約にあるもの（`gen_ai.*`・`error.type` など）はそのまま使う。Application Creator の言葉は `app_creator.*`
- 名前の一覧にバージョンを付け（`schema_url`。今は 1.0.0）、一覧が変わったらバージョンを上げる。契約テストが、一覧の指紋とバージョンの組（`NAME_DIGESTS`）を確かめる。生成 AI の規約はまだ「開発中」で名前が変わりうるため

### 約束 3：評価の記録

関門の判定も外からの採点も、同じ形で出す。OpenTelemetry の出来事 `gen_ai.evaluation.result`（`gen_ai.evaluation.name`・`gen_ai.evaluation.score.value`・`gen_ai.evaluation.score.label`・`gen_ai.evaluation.explanation`）に、バージョンの印（約束 1）と次の 2 つを足す。採点したスパンの中で出す。

- `app_creator.evaluator.kind`：`gate`（ループの中の関門）か `external`（外からの採点。M15）
- `app_creator.evaluator.version`：採点のしかたのバージョン。機械の採点は `harness-1`、LLM の採点役は `judge-<指紋>`（モデル・指示・答えの形から作る。[評価の設計](evaluation.md#judge)）

LLM の採点役の点は、名前 `judge.<観点>`・点 1〜5・理由（`gen_ai.evaluation.explanation`）で、`external` として出す。参考なので、関門にも自動の判断にも使わない。

関門は [品質ゲート](basic-design.md#gates) のもの（設計物の形・レビュー・テストが先に落ちる・差分の範囲・CI）。ラベルは `pass`・`fail`・`human`（人の確認待ち）。

{#traces}
## トレース

### トレースの単位

1 つの機能（計画）は、利用枠の待ちを挟んで何日も続く。一般のトレースの道具は短いトレースを前提にしていて、そのまま 1 本にすると開くのも探すのも重い。そこで、トレースは仕事の単位で切る（#136）。

{.label-first}
| 仕事の単位 | 根のスパン | いつ区切るか |
|---|---|---|
| タスクの 1 試行 | `task <ID>`（属性 `app_creator.attempt`） | 新しい試行に移るとき、人の確認待ちになったとき、タスクが終わったとき。人が動かし直すと、新しいトレースになる |
| 要求定義の 1 回のやり取り | `task <対話の ID>` | 人の発言を受けるたび |
| 入口の Issue の仕分け 1 回 | `intake #<番号>`（属性 `verdict`） | 仕分け 1 回ごと |
| プロダクトの取り込み 1 回 | 取り込みのタスクの試行と同じ | ― |

- 機能（計画）のスパン `plan <ID>` は、計画のトレースに 1 つだけ置く。サーバーの操作のスパンの子になる（[文脈の引き継ぎ](#traces)）
- 仕事の単位の根のスパンは親を持たず、機能のスパンへのリンク（`links`）を持つ。機能のスパンは、閉じるときに、その計画の仕事の単位の根のスパンすべてへリンクし返す。どちらからでもたどれる
- 今の試行のトレースは、タスクの進み具合（`Progress.trace_id`・`trace_span`）に持つ。ランナーが落ちても、同じトレースの続きから動く
- 画面のトレースの一覧は、仕事の単位ごとに 1 つ並び、リンクで行き来できる
- 機能全体の経過は、メトリクスと状態で見る

### 文脈の引き継ぎ

- サーバーの操作（新しいプロダクト `product create`・取り込み `product adopt`・要求定義の発言 `interview message`・始める `interview start`）は、短いスパンを観測に送り、ランナーへの依頼のファイル（`inbox/`）に W3C Trace Context の `traceparent` を書く（`ProductRequest`・`InboxItem` の `traceparent`）
- ランナーは、依頼から作る計画（`Plan.traceparent`）のトレースを、そのスパンの続きにする。計画のスパンの親がサーバーの操作のスパンになり、サーバーの操作と、それで動いた仕事が 1 本のトレースでつながる。取り込みは、fleet の登録のスパン（`product adopt`）を挟んで、取り込みの計画につながる
- ランナーは、役のコンテナを起こすとき、実行のスパンの `traceparent` を実行の指示（`RunSpec.traceparent`）に入れる。コンテナの中の起動プログラムが環境変数 `TRACEPARENT` にし、Claude Code の `claude_code.interaction` のスパンがその子になる
- サーバーとランナーは別のプロセスで、ランナーはサーバーより長く動くので、プロセスを起こすときの環境変数ではなく、依頼ごとに渡す
- 止めるスイッチはランナーの仕事を始めないので、まだつながない

{#metrics}
## メトリクス

すべてにバージョンの印のうち `app_creator.product`・`app_creator.config.version`・`service.version` を付ける。タスクの ID・機能の ID・Issue の番号のように値の種類が多いものはメトリクスに付けず、トレースで見る。名前と属性は名前の一覧（`core/telemetry.py`、版 1.3.0）にある。送る口は `TelemetrySink`（OpenTelemetry で送るのは `adapters/telemetry.py`）。

{.label-first}
| 名前 | 種類・単位 | 中身 | どこで測るか |
|---|---|---|---|
| `app_creator.gate.verdicts` | counter | 関門の判定の数（関門・ラベルつき） | 関門のスパンを閉じるとき |
| `app_creator.task.attempts_to_merge` | histogram | タスクがマージまでに使った試行の数。1 なら 1 周目で合格 | マージしたとき |
| `app_creator.wait.duration` | histogram・秒 | 利用枠で待った時間（待ちの種類 `app_creator.wait.kind` つき） | 利用枠の上限の返事が来たとき |
| `app_creator.ci.duration` | histogram・秒 | CI を待った時間。そのコミットで最初に CI の状態を見てから、結果が出るまで（結果 `app_creator.ci.result`：success・failure・missing） | CI のノードで結果が出たとき |
| `app_creator.task.stopped_for_human` | counter | 人の確認待ちで止まったタスクの数（フィンガープリントの種類 `app_creator.fingerprint.kind` つき。言い合いの上限は `tests_wrong`、起票役が「直せない」と答えたら `not_actionable`、タスク一覧が読めなければ `plan_unreadable`） | 人の確認待ちにしたとき |
| `app_creator.issue.lead_time` | histogram・秒 | 入口の Issue を作ってから（GitHub の `created_at`）、直しがマージされるまで（`fix`）か、機能のタスクがすべて終わるまで（`feature`）。種類は `app_creator.issue.kind` | 直しをマージしたとき・機能の Issue を閉じたとき |
| `app_creator.container.memory.max` | histogram・バイト | 役のコンテナ 1 回のメモリの最大（役 `gen_ai.agent.name` つき） | 役の実行が終わったとき |
| `app_creator.disk.free` | gauge・バイト | ディスクの空き（場所 `app_creator.disk.location`：host は Mac のホーム、vm は Colima） | ディスクを測るとき（1 分に 1 回まで） |

- **コンテナのメモリ**：コンテナの中の起動プログラムが、終わるときに cgroup の `memory.peak`（v1 は `memory.max_usage_in_bytes`）を読み、実行の結果（`RunRecord.memory_peak_mb`）に書く。Docker の統計はコンテナが終わると読めないので、使わない。読めなかった実行は送らない
- **ディスク**：コンテナを起こす前に空きを確かめるのと同じ 1 回の測りで送る（`DiskReading`）。Colima の空きは、小さなコンテナで `df` を動かして測る。測れなければ vm は送らない
- **リードタイム**：Dependabot の PR と、ランナーが自分で立てた Issue は入口の Issue ではないので数えない
- トークンと額は、役のコンテナの Claude Code のメトリクス（`claude_code.token.usage`・`claude_code.cost.usage`）を読む
- 止まっていた時間は、メトリクスではなく下の SLO の出来事から数える
- 画面の「品質と費用」で、すべて見られる（`/api/v1/products/<名前>/quality`）。メモリは役ごとのいちばん大きい値、ディスクは場所ごとに最後に測った値を出す

{#logs}
## ログ

Python のログにトレースの ID とスパンの ID を入れ、OTLP でも送る（`adapters/telemetry.py` のログの口）。ランナーは、タスクのノードを扱う間、そのタスクのスパンの中にいることにする。ログからトレースへ、トレースからログへ飛べる。サーバーのログは、サーバーの操作のスパンと一緒に入れる（これから）。

{#slo-events}
### SLO の出来事

[監視の目標（SLO）](slo.md) を数えるための出来事は、名前（`event_name`）の付いた OTLP のログで送る（`TelemetrySink.event`）。名前と属性は名前の一覧（`core/telemetry.py`、版 1.3.0）にある。

{.label-first}
| 出来事 | 出すところ | 属性 |
|---|---|---|
| `app_creator.fleet.heartbeat` | fleet の 1 周（30 秒に 1 回まで） | ― |
| `app_creator.fleet.stopped` | fleet を決まった形で止めたとき（SIGTERM を含む） | ― |
| `app_creator.fleet.slept` | 同じプロセスのまま時間が 2 分より飛んだとき（Mac が眠っていた） | `app_creator.fleet.slept_from`（眠り始め） |
| `app_creator.runner.recovered` | 中断していたタスクを続きから動かし直したとき | `app_creator.recovery.duration`（前の最後の生きている印からの秒） |
| `app_creator.intake.triaged` | 入口の Issue を仕分けたとき | `app_creator.intake.duration`（Issue を作ってからの秒）・`app_creator.issue.number` |
| `app_creator.task.merged` | ランナーが PR をマージしたとき | `app_creator.merge.ci_green`（マージしたコミットで CI が通っていたか） |
| `app_creator.service.started` | 常駐の fleet が起きたとき | `app_creator.service.commit_time`（動かすコードのコミットの時刻） |
| `app_creator.api.audit` | API の書き換える操作 1 つ（断ったものも。[操作の記録](api.md#audit)） | `app_creator.api.operation`・`app_creator.api.status`・`app_creator.api.key.name`・`app_creator.api.entry`・`app_creator.api.error_code`・`app_creator.product` |

{#store}
## 集め方と置き場

1. サーバー・ランナー・役のコンテナは、OTLP（HTTP）で Collector に送る。Collector は Colima のコンテナ（`application-creator-collector`、メモリの上限 256MB、イメージはダイジェストで固定）で常駐させ、受け口は Mac の中（`127.0.0.1:14318`）にだけ開く。OTLP の標準の 4318 は、ほかの道具の Collector が使っていることがあるので避ける（#139 で衝突した）。起きたかの確かめは 2xx だけを成功にし、ほかのものがポートにいれば止める。役のコンテナは、通信を絞る内側のネットワーク（`application-creator-agents`、[9.2](basic-design.md#sandbox)）の中で `http://collector:4318` に送る（プロキシを通さない）。設定は `core/collector.yaml`（プロダクトの土台と同じもの）
2. Collector は、OTLP の JSON Lines でファイルに書く（`<root>/telemetry/{traces,metrics,logs}.jsonl`。100MB を超えたら時刻の付いた名前に回し、古いものも消さない）。Application Creator の git には入れない
3. 分析と画面は、DuckDB でそのファイルを読む（`adapters/analysis.py`。回したファイルも読み、書きかけの最後の行は飛ばす）。SLO の計算は `core/slo.py`
   - 画面（品質と費用・評価）のメトリクスは、ファイルごとに読み終えたところを覚え、増えた分だけ読む（`analysis.LATEST`。系列ごとの最後の点だけを持つ）。トレースの外からの採点は、ファイルの大きさと時刻が変わったときだけ読み直す。サーバーは起きたときに先に読んでおく（#186、[ADR 0106](adr/0106-read-telemetry-incrementally.md)）
4. メモリ 8GB の Mac に合わなければ、SDK からファイルに直接書く形に切り替える。送る側は変わらない

残す期間：回し終えた観測のファイルは 1 年で消す。今書いているファイルは消さない。圧縮はしない（[ADR 0107](adr/0107-retention.md)）。

{#migration}
## 移り方

どの段も、戻すときはその段の PR だけを戻せば済む大きさにする。

1. 約束 1〜3 を型で書き、名前の一覧にバージョンを付ける。契約テストを足す
2. ランナーとサーバーが OTel の API でスパン・関門の判定・メトリクスを出す。SDK は入口で組み立てる。今の SQLite のスパンと OTLP を**両方**書く
3. Collector を常駐させ、ファイルに書く。依頼のファイルと役のコンテナに `traceparent` を渡す。作り物の役で 1 タスクを流して、ファイルにバージョンの印つきのトレース・メトリクス・ログが出ることを確かめる（`tests/integration/test_collector.py`。CI は本物の Collector で動かす）
4. DuckDB で読む画面（品質と費用・評価。M12）
5. 画面を移し終えたら、SQLite のスパンをやめる

{#products}
## プロダクトが持つもの

Application Creator が作る新しいプロダクトも、同じ形で記録を出す（M14、[基本設計書 11.6](basic-design.md#improvement)）。土台役が、言語の公式の SDK で次のものを置く。決まりは `roles/_product_baseline.md` に 1 つにまとめ、土台役の指示に差し込む。

{.label-first}
| 決まり | 中身 |
|---|---|
| 設定 | 標準の環境変数（`OTEL_*`）だけで読む |
| リソース | `service.name`（プロダクトの名前）・`service.version`（コミットか版）・`deployment.environment.name`（既定 `development`）。`OTEL_SERVICE_NAME` と `OTEL_RESOURCE_ATTRIBUTES` が勝つ |
| 送り先 | `OTEL_EXPORTER_OTLP_ENDPOINT` があるときだけ OTLP/HTTP。無ければ送らない |
| スパン | 依頼 1 つか仕事 1 つに、根のスパン 1 つ。名前に値を入れない。失敗は ERROR と `error.type` |
| 評価 | 約束 3 と同じ出来事 `gen_ai.evaluation.result` |
| 入れないもの | プロンプトと AI の出力の本文、秘密、個人の情報 |
| Collector | `.baton/collector.yaml`。Application Creator 自身と同じ設定（`core/collector.yaml`）を、そのまま写す |
| SLO の予算の知らせ | プロダクトの見張りが `repository_dispatch`（`slo-burn`）を送ると、`.github/workflows/baton-slo.yml`（ひな形のまま）が印つきの Issue を立てる。Application Creator が SLO の名前でまとめて改善項目にする（[基本設計書 11 節](basic-design.md#improvement)） |

約束のテスト（`project.json` の `contract_command`）が、メモリへの書き出しで、リソース・スパン・出来事の形を確かめる。PR と main で、ワークフロー `baton-contracts` が動かす。

- `deployment.environment` ではなく `deployment.environment.name` にする。今の規約の名前で、前の名前は非推奨になったため
- プロダクトの記録には、Application Creator のバージョンの印（約束 1 の `app_creator.*`）を付けない。プロダクトは Application Creator の外でも動くため。つなぐのは `service.version`（プロダクトのコミット）
- 作り物の役で確かめる：`tests/runner/test_product_baseline.py`（OTLP が届く・約束のテストと鮮度の検査が作り物の CI で通る）。本物の Collector に届くことは `tests/integration/test_collector.py`

{#open}
## 未決事項と推奨

{.label-first}
| 未決 | 推奨 | 決める時期 |
|---|---|---|
| Collector を 8GB の Mac で常駐させるか | **決めた：常駐させる**（2026-12-10、Mac で測った。#139）。作り物の役で 1 タスク流したときは約 40MiB。トレースとログを 60 秒で 550MB 送る負荷でも最大 115MiB（上限 256MiB の 45%）で、落ちも詰まりもなかった。本物の役ではまだ測っていない。そのときに上限に近づけば、SDK からファイルに直接書く形を考える | 決めた（M12） |
| トレースを探る道具 | まず Phoenix を手元で。Elastic License 2.0 なので、人にサービスとして出すときは Langfuse か Jaeger に替える | M12 |
| Claude Code のトレース（beta）を使うか | 使う（`CLAUDE_CODE_ENHANCED_TELEMETRY_BETA=1`）。名前が変わりうるので、画面は `claude_code.*` の名前に頼りすぎない | M11 |

{#sources}
## 出典

- [OpenTelemetry の生成 AI の出来事（gen_ai.evaluation.result）](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-events.md)（状態は「開発中」）
- [OTLP File Exporter](https://opentelemetry.io/docs/specs/otel/protocol/file-exporter/)
- [Agent SDK の OpenTelemetry](https://code.claude.com/docs/en/agent-sdk/observability)（`TRACEPARENT` の引き継ぎ、トレースは beta。2026-12-10 に確かめた）
- [観測と評価の基盤 設計とロードマップ（2026-12-10、本人了承）](https://claude.ai/artifact/9UdDiRjV4jyDzGTxotTCNi)
