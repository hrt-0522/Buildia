#!/usr/bin/env bash
# スパイク 1 を Mac で動かす。トークンはキーチェーンから取り出し、画面にもファイルにも出さない。
set -euo pipefail

cd "$(dirname "$0")"
IMAGE="baton-spike-01"
KEYCHAIN_SERVICE="baton-claude-oauth"
OUT_DIR="$(pwd)/out"

if ! command -v colima >/dev/null || ! command -v docker >/dev/null; then
  echo "colima と docker が要ります：brew install colima docker" >&2
  exit 1
fi

if ! colima status >/dev/null 2>&1; then
  echo "Colima が動いていません：colima start --cpu 4 --memory 4" >&2
  exit 1
fi

if ! TOKEN="$(security find-generic-password -a "$USER" -s "$KEYCHAIN_SERVICE" -w 2>/dev/null)"; then
  echo "キーチェーンにトークンがありません。README の手順 3 を先に行ってください" >&2
  exit 1
fi

echo "== Mac と Colima"
sw_vers -productVersion | sed 's/^/macOS /'
uname -m
colima list

echo "== イメージを作る"
docker build -q -t "$IMAGE" .

rm -rf "$OUT_DIR" && mkdir -p "$OUT_DIR"
echo "== コンテナで確かめる（メモリの上限 1.5GB）"
set +e
docker run --rm \
  --memory 1536m \
  -e CLAUDE_CODE_OAUTH_TOKEN="$TOKEN" \
  -e SPIKE_MODEL="${SPIKE_MODEL:-claude-sonnet-5-5}" \
  -v "$OUT_DIR":/out \
  "$IMAGE"
status=$?
set -e
unset TOKEN

echo "== 終了コード: ${status}（結果は $OUT_DIR/result.json）"
exit "$status"
