# Buildia

[要件定義書](docs/requirements.md) は待ち時間に使う共通ポータル（2026-12-18 追加・一部実装）と開発基盤（確定 v1.9）を扱う。[ポータルの基本設計](docs/basic-design.md#portal)で生成・素材再利用・判断AI・QR参加を説明する。試す順番は[ロードマップ](docs/roadmap-2026-12-17.md)を参照。[ネイティブ版の制作と持ち時間](docs/basic-design.md#native-flow)には[受入条件 P-25〜36](docs/requirements.md#native-flow)がある。[海賊の1問の API と接続例](docs/basic-design.md#puzzle-api)は検証用。[親アプリでの頼み方](mobile/README.md)と[iOS・Android 親アプリの起動と検査](mobile/webview/README.md)も参照。実機は未確認。以下は現行の開発基盤の説明。

人が決めた新機能を、要求定義から main へのマージまで、AI エージェントの自律的なループで実装し続けるオーケストレーションシステム。
運用で見つかった問題も、エージェントが自分で起票して直し続ける。

- フェーズ間は設計物（ファイル）だけを手渡す
- 1 エージェント = 1 タスク
- 合否は CI が機械的に決める

文書は読み手で分ける。

| 読み手 | 場所 | 中身 |
|---|---|---|
| 人と AI | `docs/*.md`（正本）→ `docs/site/*.html`（人が読むサイト。`docs/site/index.html` をブラウザで開く） | 要件定義書、共通ポータルと開発基盤の基本設計書（基盤のみ確定 v1.9） |
| AI だけ | `CLAUDE.md`、`notes/`（md） | 入口、実装計画と進み具合、スパイクの結果 |

サイトは md からコードで作る。HTML を手で直さない。

```bash
uv run python tools/build_docs.py          # 作り直す
uv run python tools/build_docs.py --check  # md とずれていないか確かめる
```

## スパイク

実装の前に、設計の前提を小さく試して確かめる。動かし方は各フォルダの README、結果は `notes/spikes.md`。

| フォルダ | 確かめること |
|---|---|
| [spikes/01-agent-sdk-colima](spikes/01-agent-sdk-colima/README.md) | Colima のコンテナで、プランのトークンを使って Agent SDK が動くか |
| [spikes/02-aws-emulator-arm64](spikes/02-aws-emulator-arm64/README.md) | AWS Emulator が arm64 のコンテナで動くか |
