# python-service@v3 の規則

憲章（`.baton/charter.md`）に加えて、この型で守ること。土台はひな形（パッケージ `app`）のとおり。

## 層
- `app.domain`：領域の型と計算だけ。標準ライブラリと pydantic のほかは import しない。HTTP・DB・ファイル・時計に触れない（時刻は引数で受ける）
- `app.adapters`：外の世界（DB・ファイル・外の API・AI のモデル）とのつなぎ。`app.domain` だけを使う
- `app.api`：FastAPI の道。受けて、`app.domain` と `app.adapters` を呼び、返すだけ。計算を書かない
- 向きは `pyproject.toml` の import-linter の約束が検査する。層を足したら約束も足す

## 約束（C1・C4）
- 道を足したら `uv run python tools/export_openapi.py` で `api/openapi.json` を作り直してコミットする
- 道の答えと送る中身は pydantic のモデルで書き、`response_model` を付ける。dict を返さない
- 失敗は `app.api` の `problem()` で Problem Details にする。`code` は英小文字と `_`（例：`item_not_found`）

## 書き方
- PEP 8 と ruff の設定のまま。名前は、関数と変数が `snake_case`、型が `PascalCase`、定数が `UPPER_CASE`
- 型の注釈を全部に付ける（mypy strict）。`Any` と `# type: ignore` を使わない
- 設定は `app.settings` に集め、環境変数から読む（`APP_` で始める）。既定の値は手元で動くもの
- 例外は握りつぶさない。外の世界の失敗は `app.adapters` で領域の例外に変える

## テスト
- 単体は `tests/unit`、E2E は `tests/e2e`（本物の uvicorn を起こして HTTP で叩く）、約束は `tests/contract`
- テストはネットワークを使わない。外の API と AI のモデルは作り物に差し替える

## 配達（基本設計書 11.10）
- 根の `Dockerfile` が、配達のイメージ（アプリだけ、root ではないユーザー）。依存を足しても、`uv.lock` から入るのでそのまま使える。変えるのは、OS のパッケージがいるときだけ
- 待ち受けるのは `APP_HOST`・`APP_PORT`（イメージでは 0.0.0.0:8000）。`GET /health` は、いつも 200 を返す（配達の生きているかの確かめに使う）
- 鍵は Buildia の前の道（Caddy）がかける。アプリで同じ鍵を確かめない。秘密をイメージに入れない
