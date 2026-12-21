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
