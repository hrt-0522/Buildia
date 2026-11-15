# baton

人が決めた新機能を、要求定義から main へのマージまで、AI エージェントの自律的なループで実装し続けるオーケストレーションシステム。
運用で見つかった問題も、エージェントが自分で起票して直し続ける。

- フェーズ間は設計物（ファイル）だけを手渡す
- 1 エージェント = 1 タスク
- 合否は CI が機械的に決める

| 文書 | 状態 |
|---|---|
| [docs/requirements.html](docs/requirements.html)（要件定義書） | 確定（v1.4） |
| [docs/basic-design.html](docs/basic-design.html)（基本設計書） | たたき台（v0.5） |

文書は HTML なので、ブラウザで開いて読みます。

## スパイク

実装の前に、設計の前提を小さく試して確かめる。

| フォルダ | 確かめること |
|---|---|
| [spikes/01-agent-sdk-colima](spikes/01-agent-sdk-colima/README.md) | Colima のコンテナで、プランのトークンを使って Agent SDK が動くか（済み：[結果](spikes/01-agent-sdk-colima/RESULT.md)） |
| [spikes/02-aws-emulator-arm64](spikes/02-aws-emulator-arm64/README.md) | AWS Emulator が arm64 のコンテナで動くか（済み：[結果](spikes/02-aws-emulator-arm64/RESULT.md)） |
