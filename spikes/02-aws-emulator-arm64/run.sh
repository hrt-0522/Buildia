#!/usr/bin/env bash
# スパイク 2 を Mac で動かす。Claude の利用枠は使わない。
set -euo pipefail

cd "$(dirname "$0")"
IMAGE="baton-spike-02"
OUT_DIR="$(pwd)/out"

if ! colima status >/dev/null 2>&1; then
  echo "Colima が動いていません：colima start --cpu 4 --memory 4" >&2
  exit 1
fi

echo "== イメージを作る（初回はパッケージを 160MB ほど取ってくる）"
start=$(date +%s)
docker build -q -t "$IMAGE" .
echo "ビルド: $(( $(date +%s) - start )) 秒"
docker image inspect "$IMAGE" --format 'イメージの大きさ: {{.Size}} バイト'

rm -rf "$OUT_DIR" && mkdir -p "$OUT_DIR"
echo "== コンテナで確かめる（メモリの上限 1.5GB。エージェントのコンテナと同じ）"
set +e
docker run --rm --memory 1536m -v "$OUT_DIR":/out "$IMAGE"
status=$?
set -e
echo "== 終了コード: ${status}（結果は $OUT_DIR/result.json）"
exit "$status"
