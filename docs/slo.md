---
title: 監視の目標（SLO）
kicker: APPLICATION CREATOR · 監視の目標
lead: Application Creator の何を見て、どこまでを良しとし、外れそうなときにどう知らせるか。5 つの SLO と、誤差の予算の減り方で知らせる決まり。
numbered: true
meta:
  - [状態, '<span class="badge draft">M12 で作っている</span> 目標の値は仮。28 日を 2 回測ってから見直す']
  - [関係する文書, '[観測の設計](observability.md)・[運用の手順](operations.md)・[品質の要件](quality.md)']
---

{#about}
## この文書について

Application Creator（道具そのもの）を動かし続けるための目標を表す。目標や知らせ方を変えた PR で一緒に直す。記録の出し方と置き場は [観測の設計](observability.md)、止まったときにすることは [運用の手順](operations.md)、起きたことの記録は [障害の振り返り](postmortems.md) にある。お手本は Textbook Creator の監視の目標（docs/operations/slo.md）。

{#principles}
## 考え方

- **人から見た良し悪しで測る。** 人が困るのは「知らないうちに止まっている」「落ちたまま戻らない」「入口の Issue が放っておかれる」「CI を通っていないものが main に入る」「直したのに古いコードで動き続ける」の 5 つ。CPU やメモリのような中の数字は目標にしない
- **設計どおりの待ちは「止まった」に数えない。** 利用枠の上限の待ち、VM のメモリの待ち、ディスクの空きの待ち、止めるスイッチ（`paused.json`）、1 日の上限、人の確認待ちは、止めない決まり（[止めない・再開する](crosscutting.md#never-stop)）のうえでの正しい動き。待ちの長さは別のメトリクス（`app_creator.wait.duration`）で見る
- **28 日の移動窓で測る。** 1 つの機能が数日〜数週間かかるため
- **目標の値は仮のもの。** 今は測っていないので、28 日の窓を 2 回測ってから見直す
- **予算を使い切ったら、新しい機能より信頼性を先にする。** 28 日で予算を使い切った指標があれば、次に進める Issue はその原因を直すものにする。1 つの出来事で予算の半分以上を使ったら、[障害の振り返り](postmortems.md) を書く

{#slos}
## 目標

どれも「良いもの ÷ 全体」の割合で、28 日の移動窓で測る。

{.label-first}
| ID | 名前 | 何を数えるか（良いもの ÷ 全体） | 目標（28 日） | 元になる記録 |
|---|---|---|---|---|
| `fleet_up` | fleet が止まらない | 最初の印から今までの 1 分ずつのうち、fleet の生きている印があった 1 分。印が無くても、決まった形で止めたあと（止めた印から次に起きるまで）と、Mac が眠っていた間は数えない。利用枠・メモリ・ディスクの待ちのあいだも fleet は回るので、良いほうに入る | 99%（予算は約 6.7 時間） | 出来事 `app_creator.fleet.heartbeat`・`stopped`・`slept` |
| `recovery` | 落ちても 2 分以内に続きから戻る | fleet の再起動のうち、2 分以内に、中断していたタスクを続きから動かし直した回数 | 99% | 出来事 `app_creator.runner.recovered`（前の最後の生きている印から、続きを動かし始めるまでの秒） |
| `intake` | 入口の Issue を 15 分以内に仕分ける | 入口の Issue（ラベル `application-creator`）のうち、立ってから 15 分以内に仕分けた（[11.1](basic-design.md#improvement) の 4 つのどれかにした）もの。止めるスイッチと 1 日の上限で手を付けずに残したものは数えない | 99% | 出来事 `app_creator.intake.triaged`（Issue を作ってから仕分けるまでの秒） |
| `merge_on_green` | CI が通っていないコミットをマージしない | ランナーがした main へのマージのうち、マージしたコミットで CI のチェックがすべて成功していたもの | 100%（破ったら必ず振り返る） | 出来事 `app_creator.task.merged`（マージしたコミットと、CI が通ったコミットが同じか） |
| `fresh_deploy` | 新しいコードで動く | Application Creator の main へのマージのうち、24 時間以内に常駐（サーバーと fleet）がそのコードで動き出したもの | 95% | 出来事 `app_creator.service.started`（動かすコードのコミットの時刻）と、手元の git の `origin/main` のコミットの時刻（squash マージなので 1 コミット = 1 マージ） |

`merge_on_green` は予算を持たない。1 件でも破れたら、その場で知らせ、振り返りを書く。

{#calc}
## 計算のしかた

- 計算はプログラムがする（合否をエージェントに決めさせない）。Collector が書いた OTLP の JSON Lines のファイル（`<root>/telemetry/{traces,metrics,logs}.jsonl`。[集め方と置き場](observability.md#store)）を DuckDB で読む
- 置き場は `src/application_creator/adapters/analysis.py`（DuckDB でファイルを読む）と `src/application_creator/core/slo.py`（SLO の定義と、予算と減り方の計算。ほかに依存しない）
- 元にするのは、名前の付いた OTLP のログ（[SLO の出来事](observability.md#slo-events)）。メトリクスは集め方（間引き・まとめ）で値が変わるので、数える元にしない
- 常駐の fleet が 5 分ごとに計算し、`<root>/runs/slo.json` に書く。その場で計算するには `python -m application_creator.runner slo --root <root>`
- 鳴り始めたときと止んだときだけ、`<root>/runs/alerts.jsonl` に 1 行足す（鳴り続けている間は書かない）

{#alerting}
## 知らせ方

### 予算の減り方で知らせる

Google の SRE Workbook の方法（複数の窓での予算の減り方）に沿う。2 つの窓を組み合わせて、急な止まりと、じわじわ進む止まりの両方を拾う。

{.label-first}
| 窓 | 知らせる線 | 拾うもの |
|---|---|---|
| 1 時間 | その 1 時間で、28 日分の予算の 2% 以上を使った | 急な止まり（例：fleet が落ちて戻らない） |
| 6 時間 | その 6 時間で、28 日分の予算の 5% 以上を使った | じわじわ進む止まり |

`merge_on_green` は窓を待たず、1 件で知らせる。

### 知らせる先

{.label-first}
| 段 | どこに | いつ |
|---|---|---|
| 記録 | 常駐の置き場所（`<root>`）の `runs/alerts.jsonl` に 1 行ずつ足す | 上の線を越えたとき（M12、#114） |
| 画面 | 常駐の画面に出す | 同じ（M12、#114） |
| GitHub の Issue | SLO の印を付けた Issue を立て、改善項目に仕分ける | これから（M14 で Issue を立てる口と仕分け、#116。評価から設定を直す案は M17、#119） |

### 予算を使い切ったら

- 新しい機能より、信頼性の直しを先にする。使い切った指標の原因を直す Issue を立て、次にそれを進める
- 1 つの出来事で予算の半分以上を使ったら、[障害の振り返り](postmortems.md) を書く

{#gaps}
## 届かないところ

1 人・1 台の Mac で動かしていることで、今の監視が届かない点。

- **見張る側が見張られる側と同じ Mac にいる。** Mac が眠る・電源が落ちると、知らせを出す側も止まる
- **Mac の受け口の見張りは SLO に入っていない。** 見張りが止まると、受け口への依頼（更新・試し）が動かない。2026-11-26 から 12 日のあいだ、誰も気づかなかった（[障害の振り返り](postmortems.md)）。今は `runs/jobs/status.json` の `at` で見分けるだけ（[運用の手順](operations.md#watcher-down)）
- **Mac の蓋を閉じた時間を「止まった」に数えない。** 要件で受け入れている（[実行環境](requirements.md#runtime)）。fleet は、同じプロセスのまま時間が飛んだことで眠りを見分ける
- **仕分けないまま放っておかれた Issue は数えに入らない。** 数えるのは仕分けた Issue だけ。仕分けが止まっていれば `fleet_up` か `intake` の遅れで見える

{#open}
## 未決事項と推奨

{.label-first}
| 未決 | 推奨 | 決める時期 |
|---|---|---|
| 目標の値 | 上の表の値で始め、28 日を 2 回測ってから見直す | 計算を始めて 2 か月後 |
| 受け口の見張りの止まりを数えるか | `fleet_up` と同じ形で、見張りの生きている印（`status.json` の `at`）の古さを数える | M12 の結果を見てから |
| 知らせを Mac の外に出すか | まず Issue で知らせる（M14）。Mac の外からの見張りは、置き場所を Mac の外に移す段で決める | M14 |

{#sources}
## 出典

- [Google SRE Workbook：Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/)（予算の減り方で知らせる方法）
- [観測と評価の基盤 設計とロードマップ（2026-12-10、本人了承）](https://claude.ai/artifact/9UdDiRjV4jyDzGTxotTCNi)
- [#114](https://github.com/hrt-0522/application-creator/issues/114)
