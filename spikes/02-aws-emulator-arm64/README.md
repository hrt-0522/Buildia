# スパイク 2：AWS Emulator が arm64 のコンテナで動くか

基本設計書 14 節の 2 つ目の確かめ。Apple シリコンの Colima（arm64）のコンテナの中で、AWS Emulator を動かす。Claude の利用枠は使わない。

| 記号 | 確かめること |
|---|---|
| A | ふつうのユーザーで起動でき、`/__admin/health` が 200 になるまでの時間 |
| B | boto3 から S3・DynamoDB・SQS をそのまま使えるか |
| C | 未実装の操作が HTTP 501 を返すか、その返り方 |
| D | エミュレーターのメモリ（何もしていないとき、資源を作ったあと） |
| E | SIGTERM できれいに止まり、作ったファイルを消すか |

## 手順（Mac のターミナルで）

Colima が動いていれば、これだけ。

```bash
cd ~/Private/Tech/Dev/application-creator
./spikes/02-aws-emulator-arm64/run.sh
```

出てきた JSON をそのまま Claude に貼る。

## 後片付け

```bash
docker rmi baton-spike-02
```

## 先に x86_64 で確かめたこと（2026-11-15、AWS Emulator 1.0.385）

Claude の作業環境（x86_64）で、コンテナを使わずに同じスクリプトを動かした。

- 起動から health が 200 になるまで 0.3〜0.4 秒。終了は SIGTERM でコード 0、`~/.aws/emulator/9297/` は消えた
- 環境に本物の `AWS_ACCESS_KEY_ID` などがあると、エミュレーターの認証情報より優先され、すべて 403 になった。スクリプトでは消してから使う（baton のコンテナにも、本物の認証情報を持ち込まない）
- DynamoDB のテーブルは、作った直後は本物と同じく `CREATING`。待たずに書くと `ResourceNotFoundException`。waiter で待てば通る
- 501 の返り方：コード `NotImplemented`、メッセージ「operation … is scaffolded but not implemented in this emulator」。1.0.385 では `appflow.ListConnectorEntities` などが 501
- メモリは何もしていないときに約 300MB、資源をいくつか作ったあとに約 340MB（ドキュメントの「約 160MiB」より大きい）
