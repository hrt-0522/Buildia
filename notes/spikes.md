# スパイクの結果

実装の前に、基本設計の前提を小さく試して確かめた記録。動かし方は各フォルダ（`spikes/`）の README。

環境：MacBook Air（M3、メモリ 8GB、macOS 26.3）、Colima（aarch64、CPU 4、メモリ 4GB）、コンテナのメモリの上限 1.5GB、ふつうのユーザーで実行。

## 1. Agent SDK がプランのトークンで動くか（確認済み、2026-11-15）

Agent SDK 0.2.182（同梱の Claude Code 2.1.325）、モデル claude-sonnet-5-5。`spikes/01-agent-sdk-colima/`

| 確かめること | 結果 |
|---|---|
| 認証 | 成功。`apiKeySource` は none で、プランの利用枠で動いた。401 は起きなかった |
| 書き込みの制限 | Write ツールは、フックで範囲の外を拒否できた。ただし下の 1 |
| 利用枠の情報 | 最初に 1 回 `RateLimitEvent`（status: allowed、type: five_hour、resetsAt: 2026-11-16 02:20 JST）。`utilization` は null。raw に `unifiedWindows` がある |
| メモリ | コンテナの最大 190MB（ファイル 2 つを書くだけの小さな作業） |
| 量 | 5 ターン、6.1 秒。キャッシュ作成 15,386、キャッシュ読み 29,881、出力 489 トークン。API の定価に直すと約 0.07 ドル（実際の支払いはない） |

見つかったこと

1. **フックは Write ツールしか止めない。Bash からは素通りできる。** エージェントは最初に Bash（`printf 'x' > /work/forbidden.txt`）で書こうとした。止まったのは Bash が承認待ちのまま拒否されただけ。`allowed_tools` は承認なしで使える道具の一覧で、使える道具を絞るのは `tools`。→ 基本設計書 6 節で、OS の側（読み取り専用のマウント）・道具の側・差分の側の 3 重に守る形に直した
2. **毎回、前提の指示（約 15,000 トークン）をキャッシュに作り直す。** コンテナを毎回捨てるため。→ 実行 1 回あたりのキャッシュ作成のトークンをメトリクスで見る
3. **`utilization` は届かない。** → `rejected` を受けたら戻る時刻まで待つ
4. **メモリは思ったより少ない。** ただしテストもエミュレーターも動かしていない。→ 同時に 2 つのまま、実際のタスクで測って見直す

## 2. AWS Emulator が arm64 のコンテナで動くか（確認済み、2026-11-16）

AWS Emulator 1.0.385（2026-11-14）、Debian パッケージ（arm64）。Claude の利用枠は使わない。`spikes/02-aws-emulator-arm64/`

| 確かめること | 結果 |
|---|---|
| 起動 | 0.47 秒で `/__admin/health` が 200 |
| SDK から使う | boto3 から S3・DynamoDB・SQS がすべて成功。STS の呼び出し元は `arn:aws:iam::000000000000:user/emulator` |
| 未実装の操作 | `appflow.ListConnectorEntities` が HTTP 501、コード `NotImplemented`、メッセージ「operation ListConnectorEntities is scaffolded but not implemented in this emulator」 |
| メモリ | エミュレーターの RSS は待機 289MB、資源を作ったあと 327MB。コンテナ全体（cgroup）の最大 246MB |
| 止め方 | SIGTERM で終了コード 0。`~/.aws/emulator/9297/` は消えた |
| イメージ | 365MB、初回のビルド 47 秒 |

見つかったこと

1. **本物の AWS の認証情報が環境にあると、すべて 403。** → ランナーはコンテナを起こすときに `AWS_ACCESS_KEY_ID`・`AWS_SECRET_ACCESS_KEY`・`AWS_SESSION_TOKEN`・`AWS_PROFILE` を消す（基本設計書 9.4 節）
2. **DynamoDB のテーブルは作った直後は `CREATING`。** waiter で約 3 秒で `ACTIVE`。→ テスト作成役の指示に入れる
3. **501 の形。** → フィンガープリントで「エミュレーター未対応」を見分ける条件（基本設計書 11.2 節）。未実装の操作は版で変わる
4. **S3 Select は 405 `MethodNotAllowed`。** 本物の AWS でも新規の利用者には閉じた機能なので、それに合わせた返り方と思われる。405 は未対応として扱わない
5. **RSS と cgroup の値が合わない。** RSS が共有ライブラリなどを数えるため。→ 上限を決めるときは cgroup の値を見る

直したこと：`run.sh` が macOS の bash 3.2 で `status�: unbound variable` になった。`$status（` の全角の括弧を変数名の続きとして読んでいた。`${status}` に直した（スパイク 1 も同じ）。
