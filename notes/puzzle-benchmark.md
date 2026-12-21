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

## SmolLM2 で再現する（#291、開発専用）

[ADR 0073](../docs/adr/0073-puzzle-inference.md) の手順。Linux x86-64、Python 3.12、uv、GCC/G++、AVX2・FMA・F16C がある CPU を使う。
通常起動と CI では取得も推論もしない。以下は配布条件と接続許可を確認した環境で、リポジトリ直下から実行する。
作業ツリー外の自分だけが使える一時ディレクトリを使い、終了時に破棄する。

### Docker 公式 ai/smollm2 の取得

`135m-q4_K_M` のマニフェストと層を固定する。匿名 pull の資格情報はメモリ内だけで扱い、
配布先への転送時は付けない。通信の詳細ログは無効にしておく。拒否やダイジェスト違いなら中止する。

```bash
export RUN291="$(mktemp -d)"
python3 - <<'PY'
import hashlib, json, os, pathlib, urllib.error, urllib.request
from urllib.parse import urlsplit

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def pull():
    get = urllib.request.build_opener(NoRedirect).open
    auth = "https://auth.docker.io/token?service=registry.docker.io&scope=repository:ai/smollm2:pull"
    token = json.load(get(auth, timeout=10))["token"]
    def registry(path):
        headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.oci.image.manifest.v1+json, application/vnd.oci.image.index.v1+json"}
        req = urllib.request.Request("https://registry-1.docker.io/v2/ai/smollm2/" + path, headers=headers)
        return get(req, timeout=30)

    manifest = registry("manifests/135m-q4_K_M").read(65536)
    if hashlib.sha256(manifest).hexdigest() != "eb3483481647229668c7625b080c2d6a632bf49535e0714198de5c026d4f41a5":
        raise ValueError
    layer, = json.loads(manifest)["layers"]
    try:
        response = registry("blobs/" + layer["digest"])
    except urllib.error.HTTPError as error:
        if error.code not in (302, 307):
            raise
        location = error.headers["Location"]
        target = urlsplit(location)
        if target.scheme != "https" or target.netloc not in ("production.cloudfront.docker.com", "d3fo0g5hm7lbuv.cloudfront.net"):
            raise ValueError
        response = get(location, timeout=30)
    data = response.read(layer["size"] + 1)
    if len(data) != layer["size"] or "sha256:" + hashlib.sha256(data).hexdigest() != layer["digest"]:
        raise ValueError
    with (pathlib.Path(os.environ["RUN291"]) / "model.gguf").open("xb") as file:
        file.write(data)

try:
    pull()
except Exception:
    raise SystemExit("取得または照合に失敗") from None
PY
```

### 起動と停止

先に通常の `uv sync --locked` で Python 3.12 の環境を用意する。次の任意依存を入れるのは推論用の一時環境だけ。
起動時にも GGUF の SHA-256（`ed5fa30c487b282ec156c29062f1222e5c20875a944ac98289dbd242e947f747`）を検査する。

```bash
uv venv --python 3.12 "$RUN291/.venv"
CC=gcc CXX=g++ CMAKE_BUILD_PARALLEL_LEVEL=4 \
  CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DLLAMA_CURL=OFF" \
  uv pip install --python "$RUN291/.venv/bin/python" llama-cpp-python==0.3.38
PYTHONPATH="$RUN291/.venv/lib/python3.12/site-packages" \
  .venv/bin/python tools/puzzle_inference.py "$RUN291/model.gguf"
```

`ready` の後、別の端末で次を実行する。推論先は同時に1件だけ扱う。利用者を信頼できる同一マシンで使う。
ゲーム API を直接試す場合は2行目の代わりに3行目を実行する。各サーバーは Ctrl+C で停止し、設定は unset する。

```bash
export BUILDIA_PUZZLE_PORT=8792 BUILDIA_PUZZLE_MODEL=smollm2-135m
uv run --offline python tools/puzzle_benchmark.py --local --repeat 10
uv run --offline uvicorn buildia.portal_api:app --host 127.0.0.1 --port 8791 --workers 1 --no-access-log
unset BUILDIA_PUZZLE_PORT BUILDIA_PUZZLE_MODEL
```

### 実測（2026-12-21 UTC）

基準 `2e591bc6`、Codex Cloud、AMD EPYC 9V74（CPU 上限4個相当、メモリ上限16 GiB）、CPU 推論。
Python 3.12.14、llama-cpp-python 0.3.38、SmolLM2 135M Instruct Q4_K_M（105,454,144 バイト）。
生成と入力処理は各4スレッド、文脈1024、上限128トークン、温度0、seed 291。
既存の Plan から生成した文法で JSON を制約する。印、左右、配置、操作の値はモデルが決める。
モデルに渡す可変の条件は印と操作のみ。短時間の希望と5分指定による差は評価していない。

上記 `--local --repeat 10` を使用。4条件×10回を各経路で逐次処理した。推論先は事前に9件の動作確認済み。
時間は出題 API の server_ms。平均は合計を40で割った値。取得、ビルド、起動、採点、端末の表示は含まない。

| 経路 | 出題成功 | 提案 | 有効・採用 | 却下 | 採用後の指定違反 | 出題失敗 | 正誤とも一致 | 合計 ms | 平均 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rule | 40/40 | 対象外 | 対象外 | 対象外 | 0 | 0 | 40/40 | 60.765 | 1.519 |
| local | 40/40 | 40/40 (100%) | 30/40 (75%) | 10/40 (25%) | 0 | 0 | 40/40 | 33809.876 | 845.247 |

却下は配置と操作の矛盾10件。指定違反、その他、案なしは各0件。却下時はルールで出題した。
初回は左の印を先に生成し、条件を JSON で伝えた。40件中40件が提案、10件が採用、20件が指定違反、10件が矛盾。
ルール計51.448 ms、推論計35982.133 ms。両経路で出題失敗と採用後の違反は0件、正誤とも40件一致。
その結果を見て印の生成順と指示文を変更したため、上表は調整に使った条件での再測定となる。

- 別途、4条件に含まれない星＋並べる、月＋めくる、印なしで操作だけを指定した2通り、両方指定なしを各1回試した。
  実 HTTP で5件とも型を通り、案は5種類、希望と組合せを満たす案は3件だった。
- 別プロセスのゲーム API と推論先を同時に起動し、4条件を各2回出題。8件とも成功した。
  別々の試行で正解と不正解を1回ずつ回答し、回答 API は正解4件、不正解4件をすべて期待どおりに判定した。
- 温度0で同じ条件を繰り返した。40件を独立した未知の問題として採用率を一般化できない。
  出題・採点の成功率はフォールバック込み。ルールより待ち時間が増えた。Cloud の負荷や CPU によって時間は変わる。
  同時利用、実機の P-16、他のモデルの性能は未測定。

## 成立する組に絞った実測（#299、2026-12-21 UTC）

[ADR 0074](../docs/adr/0074-puzzle-grammar.md) に従い、生成前に指定された印と操作で候補を絞る。
GBNF の各選択肢は1問分の JSON 全体で、配置と操作は pair＋tap または single＋flip。
左の印は常に2通りあり、未指定の印や操作もモデルが生成する。応答の書き換えと再試行はしない。
上の #291 は変更前の記録。現在の手順では次の設定を使う。

### 再現する順序

通常は上記の `uv sync --locked` を使う。#299 の Cloud では `actionlint-py` のビルド中に取得先が HTTP 403 を返した。
この場合は `uv sync --locked --no-install-package actionlint-py` でその1件だけを除外し、下記のように
`.venv/bin/python` で実行した。`uv run` では再同期で同じ取得を試みることがある。

この同期だけではワークフローの検査は済まない。今回は同じ `uv.lock` で準備済みの前回の作業ツリーから
`../Buildia/.venv/bin/actionlint` を今回のリポジトリ直下で実行した。利用できる同じ版がなければ、
取得制限やロックを変更せず、未実施と明記して GitHub CI の結果を確認する。

1. 上記の公式 GGUF と隔離環境を用意して推論先を起動する。温度2.5、top_p 1.0、min_p 0、seed は起動後299から1件ずつ進む。途中で他の要求を入れない。
2. 別の端末でリポジトリの直下から以下を順に実行する。最初の40件は既存の出題 API の比較、次の90件は提案だけの集計。集計には問題本文や個々の回答を出さない。
3. 最後の画面試験は Node.js 24 と Chromium を用意して実行する。推論先を停止し、設定を解除して一時領域を破棄する。

```bash
export BUILDIA_PUZZLE_PORT=8792 BUILDIA_PUZZLE_MODEL=smollm2-135m
.venv/bin/python tools/puzzle_benchmark.py --local --repeat 10
.venv/bin/python - <<'PY'
import asyncio
from collections import Counter
from itertools import product
from buildia.puzzle_composer import Conditions, LocalComposer

async def measure():
    client = LocalComposer.configured()
    if client is None:
        raise SystemExit("設定なし")
    cases = [Conditions(t, m, False, False)
             for t, m in product((None, "moon", "star"), (None, "pair", "flip"))]
    plans = {c: Counter() for c in cases}
    for _ in range(10):
        for c in cases:
            p = await client.propose(c)
            if p and p.matches(c):
                plans[c][p] += 1
    print("valid, distinct, left_star, target_star, flip")
    for counts in plans.values():
        items = list(counts.elements())
        print(len(items), len(counts), sum(p.left == "star" for p in items),
              sum(p.target == "star" for p in items), sum(p.mode == "flip" for p in items))

asyncio.run(measure())
PY
(cd mobile/webview && npm ci && BUILDIA_CHROMIUM=/usr/bin/chromium npm run test:local)
unset BUILDIA_PUZZLE_PORT BUILDIA_PUZZLE_MODEL
```

### 同じ4条件での比較

基準 `272c6e4b`、Cloud の AMD EPYC 9V74（CPU 上限4個相当）、Python 3.12.14。
SmolLM2 135M Instruct Q4_K_M と llama-cpp-python 0.3.38、スレッド数・文脈・出力上限は #291 と同じ。
起動後の初回から計測。時間は出題 API の server_ms で、UI・採点・モデル起動を含まない。

| 経路 | 出題 | 提案 | 有効・採用 | 却下 | 採用後の違反 | 出題失敗 | 正誤とも一致 | 合計 ms | 平均 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rule | 40/40 | 対象外 | 対象外 | 対象外 | 0 | 0 | 40/40 | 91.612 | 2.290 |
| local | 40/40 | 40/40 | 40/40 (100%) | 0 | 0 | 0 | 40/40 | 35034.439 | 875.861 |

#291 で10件あった配置と操作の矛盾は0件。指定違反、その他の却下、案なしも各0件。
ルールより時間がかかる。全件採用は今回の条件での結果であり、遅延や不通では引き続きルールへ戻る。

### 指定の有無と偏り

上記の集計は各行10回。案の種類は左の印・探す印・配置と操作の組を合わせて区別した。
採用前の提案を `LocalComposer.propose` で受け、型と条件を通ったものだけを数えた。採用件数には加えていない。

| 探す印 | 操作 | 有効 | 案の種類 / 許容数 | 左が星 | 探す印が星 | めくる |
|---|---|---:|---:|---:|---:|---:|
| 未指定 | 未指定 | 10 | 5/8 | 3 | 6 | 5 |
| 未指定 | 並べる | 10 | 3/4 | 2 | 1 | 0 |
| 未指定 | めくる | 10 | 3/4 | 1 | 6 | 10 |
| 月 | 未指定 | 10 | 4/4 | 3 | 0 | 6 |
| 月 | 並べる | 10 | 2/2 | 5 | 0 | 0 |
| 月 | めくる | 10 | 2/2 | 4 | 0 | 10 |
| 星 | 未指定 | 10 | 3/4 | 9 | 10 | 7 |
| 星 | 並べる | 10 | 2/2 | 6 | 10 | 0 |
| 星 | めくる | 10 | 2/2 | 5 | 10 | 10 |

90件すべてが有効で、9条件すべてで同じ依頼から複数の案を得た。左が星は38/90件（42.2%）。
探す印が未指定のとき星は13/30件、操作が未指定のときめくる案は18/30件。
条件別には左が星の割合が1/10から9/10まで開いた。許容集合の全列挙は文法の試験で確認した。
実測で全候補が出たわけではなく、均等性や他のモデルでの性能は保証できない。

調整前の温度1.2でも比較40件はすべて採用（ルール計112.054 ms、推論計33888.633 ms）。
同じ順の追加90件では左が星は11件で、月とめくる操作を指定した10件はすべて同じ案だった。
この偏りを見て温度を2.5に上げ、推論先を再起動して全手順を繰り返した。調整と評価に同じ条件を使っている。

### 実モデルから画面まで

Node.js 24.22.3、Chromium 156.0.8078.79、390×620 CSS ピクセル。明示した `npm run test:local` で
実 API をループバックに起動し、React 親アプリで例を選んで送信した。OS と WebView の受け渡し部分は試験用。
オフライン Chromium で同梱 HTML をタップし、回答 API の結果と画面を照合した。閉じた後の削除応答、
回答の再送拒否、入力欄への復帰も検査した。実機の P-16、読み上げ、端末固有の挙動は対象外。

- 横並びとめくる操作で正解・不正解を各1回、計4回完了。採用4件、ルール復帰0件。
- 試験専用プロセスで提案と選択結果のオブジェクトの同一性を毎回確認する。同じ値の複製は採用に数えない。
  試行ごとに観測1件と採用を要求し、最後に完了・採用・復帰の件数を表示する。
- 推論先を停止した対照では4件とも遊べたが採用0件、復帰4件で試験は意図どおり失敗した。
  通常の `npm test` はローカルモデルを起動せず、模擬応答で採否の観測を検査する。

### 推論期限を超える模擬応答の検査（PR #301 追補）

通常の `npm test` ではループバックの模擬先が有効な案の送信を3秒遅らせる。推論の2秒制限で接続が閉じ、
ルールで出題した後、試験用の API で出題応答だけをさらに250ミリ秒遅らせる。画面試験でこの出題を待つ枠は5秒。
採用0件・復帰1件と、採点から閉じて入力に戻るまでを確認する。製品の期限や他の応答待ちは変えない。
`npm run test:local` は引き続き4件すべてで実提案の採用を要求する。
