# スパイク 2 の結果（2026-11-16）

MacBook Air（M3、メモリ 8GB）、Colima（aarch64）、AWS Emulator 1.0.385（2026-11-14）、コンテナのメモリの上限 1.5GB、ふつうのユーザー（uid 1000）。

| 記号 | 確かめること | 結果 |
|---|---|---|
| A | 起動と health | 0.47 秒で `/__admin/health` が 200 |
| B | boto3 から S3・DynamoDB・SQS | すべて成功（STS の呼び出し元は `arn:aws:iam::000000000000:user/emulator`） |
| C | 未実装の操作の返り方 | `appflow.ListConnectorEntities` が HTTP 501、コード `NotImplemented`、メッセージ「operation ListConnectorEntities is scaffolded but not implemented in this emulator」 |
| D | メモリ | エミュレーターの RSS は何もしていないときに 289MB、資源を作ったあとに 327MB。コンテナ全体（cgroup）の最大は 246MB |
| E | 止め方 | SIGTERM で終了コード 0。`~/.aws/emulator/9297/` は消えた |

イメージの大きさは 365MB、初回のビルドは 47 秒。

## 見つかったこと

1. **本物の AWS の認証情報が環境にあると、すべて 403 になる**（x86_64 で先に確かめた）。ランナーはコンテナを起こすときに `AWS_ACCESS_KEY_ID`・`AWS_SECRET_ACCESS_KEY`・`AWS_SESSION_TOKEN`・`AWS_PROFILE` を消す。
2. **DynamoDB のテーブルは作った直後は `CREATING`**。waiter で待つと、この環境では約 3 秒で `ACTIVE` になった。プロダクトのテストも待つ必要がある。
3. **501 の形が分かった**。フィンガープリントで「エミュレーター未対応」を見分ける条件に使う。どの操作が未実装かは版で変わる。
4. S3 Select（`select_object_content`）は 501 ではなく 405 `MethodNotAllowed`。本物の AWS でも新規の利用者には閉じられている機能なので、それに合わせた返り方と思われる。405 は未対応として扱わない。
5. RSS（289〜327MB）とコンテナ全体の最大（246MB）が合わないのは、RSS が共有のライブラリなどを数えるためと思われる。上限を決めるときは cgroup の値を見る。

## 直したこと

- `run.sh` の最後の行が、macOS の bash 3.2 で `status�: unbound variable` になっていた。`$status（` の全角の括弧を変数名の続きとして読んでいた。`${status}` に直した（スパイク 1 の `run.sh` も同じ）。
