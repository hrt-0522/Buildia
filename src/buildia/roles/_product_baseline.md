### 観測の約束（OpenTelemetry）

- 言語の公式の OpenTelemetry の SDK を使う。設定は標準の環境変数（`OTEL_*`）で読む。独自の名前の環境変数を作らない
- 初期化は 1 か所に置く（例：`src/<名前>/telemetry.py`）。入口（サーバーの起動・CLI・ジョブ）の最初で 1 回だけ呼び、終わるときに送り切る（shutdown）
- リソースの属性
  - `service.name`：プロダクトの名前
  - `service.version`：git のコミットか版
  - `deployment.environment.name`：動かす場所（既定は `development`）
  - `OTEL_SERVICE_NAME` と `OTEL_RESOURCE_ATTRIBUTES` があれば、そちらを優先する
- 送り先：`OTEL_EXPORTER_OTLP_ENDPOINT` があるときだけ、OTLP/HTTP で送る。無ければ何も送らない（テストと手元では送らない）
- スパン：依頼 1 つ（HTTP のリクエスト 1 つ）か、仕事 1 つ（ジョブ・CLI の 1 回）につき、根のスパンを 1 つ出す
  - 名前は短く、決まったものにする（例：`GET /items/{id}`、`job import`）。ID などの値を名前に入れない
  - 失敗したら、状態を ERROR にし、`error.type` を付ける
- 評価の結果（採点・判定・AI の出力の評価）は、そのスパンの出来事 `gen_ai.evaluation.result` にする。属性は `gen_ai.evaluation.name`・`gen_ai.evaluation.score.value`・`gen_ai.evaluation.score.label`、あれば `gen_ai.evaluation.explanation`
- 規約にある名前（`http.*`・`error.type`・`gen_ai.*` など）はそのまま使う。プロダクトの言葉の属性は `<プロダクトの名前>.*` にする
- 属性と出来事に入れないもの：プロンプトと AI の出力の本文、秘密（トークン・パスワード・鍵）、個人の情報（名前・メール・住所・IP アドレス）

### 約束のテスト（`contract_command`）

- `contract_command` は、約束のテストだけを動かす。ネットワークを使わない。`test_command` にも含めてよい
- 観測：SDK のメモリへの書き出し（例：Python の `InMemorySpanExporter`）に向けて初期化し、仕事を 1 つ動かして確かめる
  - リソースに `service.name`・`service.version`・`deployment.environment.name` がある
  - 根のスパンが 1 つ出て、名前が決まったものになっている
  - 評価を出す仕事なら、`gen_ai.evaluation.result` の出来事と、その属性がある
  - `OTEL_EXPORTER_OTLP_ENDPOINT` が無いときは、OTLP の書き出しを作らない
- HTTP の API があるとき
  - 約束は OpenAPI 3.1 で `api/openapi.json` に置く。コードから書き出せる道具（例：FastAPI）なら、コードから書き出し、食い違いをテストで落とす
  - 失敗は Problem Details（RFC 9457、`application/problem+json`）で返す。`type`・`title`・`status`・`detail` と、呼ぶ側が分けるための `code` を持つ
  - 実装の答え（失敗の答えも）が `api/openapi.json` に合うことを、テストで確かめる（例：Schemathesis、その言語の道具）
- HTTP の API が無ければ、API の約束のテストは要らない。基本設計書にそう書く

### Collector

`.baton/collector.yaml` は、手元で記録を見たいときに使う OpenTelemetry Collector の設定。OTLP/HTTP（4318 番）で受け、`/telemetry/` に JSON Lines で書く。プロダクトを動かすときに `OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318` を渡す。
