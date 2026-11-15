# baton（AI 向けの入口）

人が決めた新機能を、要求定義から main へのマージまで、AI エージェントの自律的なループで実装し続けるオーケストレーションシステム。

## 最初に読むもの

| もの | 場所 | 読み手 |
|---|---|---|
| 要件定義書 | `docs/requirements.html` | 人（確定 v1.5） |
| 基本設計書 | `docs/basic-design.html` | 人（確定 v1.0） |
| 実装計画と進み具合 | `notes/plan.md` | AI |
| スパイクの結果 | `notes/spikes.md` | AI |

作業を始める前に `notes/plan.md` の「進み具合」を見て、今どの段かを確かめる。段を終えたら、そこを更新する。

## 文書の約束

- **人が読む文書は HTML**（`docs/`）。共通の CSS は `docs/assets/docs.css`。サイドバーは `python3 tools/docs_nav.py` で作り直し、手で書かない。ページを足したら `tools/docs_nav.py` の `PAGES` に足す
- **AI が読むだけの文書は md**（`notes/` と、このファイル）
- **プログラムが検査するものは JSON**（JSON Schema 付き）。HTML と両方あるときは JSON が正本
- 人に見せる文書は平易な日本語で、1 文を短く

## 絶対に守ること（要件定義書より）

- 1 エージェント = 1 タスク
- 合否はエージェントに判断させない。CI とプログラムが決める
- 推論が要る処理だけをエージェントに、決まった手順はプログラムに
- エージェントのコンテナに GitHub の書き込み権限と本物の AWS の認証情報を渡さない

## 開発の約束

- ブランチ名は Conventional Branch（`feature/…`、`fix/…`、`docs/…`、`chore/…`）、コミットは Conventional Commits
- 動かす Mac は MacBook Air（M3、メモリ 8GB）。コンテナは Colima。同時に動かすエージェントは 2 つまで
- 利用枠（Claude のプラン）を使う確かめは最小限にする。先に作り物の役で確かめる
