# 海賊の1問を同じ条件で比べる（#294）

リポジトリの直下で実行する。依存を用意済みなら次の手順は通信しない。

```sh
uv run --offline python tools/puzzle_benchmark.py --help
uv run --offline python tools/puzzle_benchmark.py --repeat 10
uv run --offline pytest -q tests/test_puzzle_benchmark.py
```

1人用の星と月を各1問、さらに星はめくる操作、月は並べる操作を指定して各1問頼む。
この4条件を同じ順で繰り返す。標準は5回。上限の64回で API の保管枠256件に達する。
経路ごとに新しいアプリを作り、1件ずつ処理する。箱の位置は通常どおり変わり得る。

- `rule` はルールだけで出題する。設定があっても推論を使わない。
- `mock_*` は既存の LocalComposer の HTTP 通信をプロセス内で置き換える。
  正常、印または操作の指定違反、形式不正、利用不能（503）、タイムアウトの5通り。
  タイムアウトは待たずに例外を起こす。時間からモデルの性能は分からない。
- 単独の開発プロセスで使う。計測中は関数を一時的に差し替えるため、他の処理と並行して呼ばない。

## 実推論を許可された環境でだけ使う手順（#291 用）

[既存の接続設定](../docs/basic-design.md#puzzle-api) の `BUILDIA_PUZZLE_PORT` と
`BUILDIA_PUZZLE_MODEL` が有効で、同じマシンに推論先がある場合だけ、次を実行する。

```sh
uv run --offline python tools/puzzle_benchmark.py --local --repeat 10
```

`--offline` は uv の取得を止める。明示した `--local` は模擬を省き、ルールと実接続を比べる。
接続先は `http://127.0.0.1:<ポート>/v1/chat/completions` のみ。モデルの取得や起動はしない。
設定なし・不正ならルールだけを実行し、実推論を「未測定」と表示する。
「実接続を試行」でも、提案が返ったかは件数で確認する。

## 集計の読み方

| 項目 | 数え方 |
|---|---|
| trials / issued / failed | 出題を頼んだ件数、HTTP 200 の件数、それ以外の件数 |
| proposed / valid | 型を通った提案数、そのうち配置と操作が合い、固定例の指定も守った数 |
| accepted / violations | 選択処理が提案そのものを返した数、そのうち指定に反した数。値の一致では数えない。採用後の出題失敗も別に数える |
| rejected | 不採用の理由別件数。指定違反は mismatch、配置と操作の矛盾は inconsistent、有効でも不採用なら other |
| grading_ok | 出題後、同じ初期状態から両方の箱を別々に選び、既存の判定が正答・誤答とも指定の印に合い、操作も指定どおりだった問題数。issued と比べる |
| server_ms | 全試行の合計ミリ秒。アプリ内で出題要求を受けて応答を返し始めるまで。推論待ちと失敗を含み、採点照合と端末側の処理は含まない |

模擬では形式不正を invalid、利用不能を unavailable、時間切れを timeout に分ける。
実接続で LocalComposer が提案を返さない場合は no_plan にまとめる。原因は推測しない。
[端末の P-16](../docs/requirements.md) は送信から WebView が操作に反応するまでを同じ端末で別に測る。
