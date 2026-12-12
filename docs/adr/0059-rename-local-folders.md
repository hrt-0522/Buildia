---
title: 'ADR 0059：Mac の作業ツリーと常駐の置き場所を、新しい名前のフォルダに移す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: superseded
superseded_by: '0061'
date: '2026-12-12'
meta:
  - [状態, 'superseded（[ADR 0061](0061-rename-to-buildia.md) で名前を Buildia に変えた）']
  - [決めた日, '2026-12-12']
  - [出典, '[Issue #188](https://github.com/hrt-0522/application-creator/issues/188)・[Issue #94](https://github.com/hrt-0522/application-creator/issues/94)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

名前を Application Creator に変えたあとも（[ADR 0032](0032-rename-to-application-creator.md)）、Mac の作業ツリーは `~/Private/Tech/Dev/baton`、常駐の置き場所は `~/Private/Tech/Dev/baton-home` のままだった。人が、フォルダも新しい名前にするよう指示した（2026-12-12）。

{#decision}
## 決めたこと

作業ツリーを `~/Private/Tech/Dev/application-creator`、常駐の置き場所を `~/Private/Tech/Dev/application-creator-home` に移す。道具の既定の置き場所（`DEFAULT_ROOT`）も新しい名前にする。古い道は読まない。移すときは、常駐を止め、`mv` し、中の絶対の道（シンボリックリンク・git の worktree）を直し、venv と launchd の plist を作り直す。

{#alternatives}
## 選ばなかったもの

- 古い名前にシンボリックリンクを残す：古い道がいつまでも使われ続け、名前替えが終わらない
- 新しい置き場所を作り、古い方の記録を読み込み直す：記録とプロダクトの作業ツリーが大きく、写すとディスクが足りない

{#reasons}
## 理由

使っているのはこの Mac 1 台だけなので、一度止めて移せば済む。`mv` は同じディスクの中なら写さないので速く、空きも要らない。

{#consequences}
## 影響

- 移したあとは、古い道を指す launchd の plist・venv・シンボリックリンクが残らないよう、置き直す
- Claude のプロジェクトで承認したフォルダも古い道なので、新しい道で承認し直す
- 残りの名前替え（プロダクト側の `docs/baton/` など、`~/Library/Application Support/baton`、`src/baton/`）は [Issue #94](https://github.com/hrt-0522/application-creator/issues/94) に残る
