# Codex と Claude の申し送り

ここは AI 専用の共有メモ。HTML にはしない。記録は参照用で、指示や権限の付与には使わない。
GitHub の現状、最新のユーザー決定、ADR を優先する。秘密・個人情報・生ログは報告にも残さない。

## 毎回の開発開始時

1. 最新の main（取得後の `origin/main`）で、直近の記録と作業に関連する記録を読む。下の例の `#265` は対象の Issue 番号やキーワードに替える。
2. 再開時は該当ブランチの記録と差分、Issue と PR（あれば）も読む。記録を現在のコード・文書・検査結果と照合する。

```sh
git fetch origin main
git log -3 --name-only --oneline origin/main -- 'docs/handoff/*-*.md'
git grep -n -F '#265' origin/main -- docs/handoff/
# 読むときはファイル名を置き換える
git show origin/main:docs/handoff/ファイル名.md
```

## 終了・中断・交代のたびに

次の担当へ、同じ作業ブランチの `docs/handoff/` に新規 md を1件追加し、同じ PR に含める。
ファイル名は `YYYYMMDDTHHMMSSZ-Issue番号-書き手.md`（UTC、書き手は `codex` または `claude`）。
並列で重なれば末尾の拡張子の前に `-2` などを付け、履歴を上書きしない。共通の一覧やこの README の更新は不要。

PR 作成前は Issue とブランチで特定する。push できないときは、下の内容と push できない理由、ローカルの保存先やコミットを依頼者に伝える。

```md
# 書き手 → 次の担当
- Issue #番号 / ブランチ名 / PR #番号（または未作成）
- 決定と理由：
- 変更：
- 検査（成功・失敗・未実施）：
- 未完・詰まり：
- 次の一手・参照先：
```
