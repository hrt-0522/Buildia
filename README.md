# baton

人が決めた新機能を、要求定義から main へのマージまで、AI エージェントの自律的なループで実装し続けるオーケストレーションシステム。
運用で見つかった問題も、エージェントが自分で起票して直し続ける。

- フェーズ間は設計物（ファイル）だけを手渡す
- 1 エージェント = 1 タスク
- 合否は CI が機械的に決める

文書は読み手で分ける。

| 読み手 | 場所 | 中身 |
|---|---|---|
| 人 | `docs/`（HTML。`docs/index.html` をブラウザで開く） | 要件定義書（確定 v1.5）、基本設計書（確定 v1.0） |
| AI | `CLAUDE.md`、`notes/`（md） | 入口、実装計画と進み具合、スパイクの結果 |

HTML のサイドバーは `python3 tools/docs_nav.py` で各ページの見出しから作り直す。手で書き換えない。

## スパイク

実装の前に、設計の前提を小さく試して確かめる。動かし方は各フォルダの README、結果は `notes/spikes.md`。

| フォルダ | 確かめること |
|---|---|
| [spikes/01-agent-sdk-colima](spikes/01-agent-sdk-colima/README.md) | Colima のコンテナで、プランのトークンを使って Agent SDK が動くか |
| [spikes/02-aws-emulator-arm64](spikes/02-aws-emulator-arm64/README.md) | AWS Emulator が arm64 のコンテナで動くか |
