---
title: 'ADR 0032：名前を Baton から Application Creator に変える'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: superseded
superseded_by: '0061'
date: '2026-12-08'
meta:
  - [状態, 'superseded（[ADR 0061](0061-rename-to-buildia.md) で名前を Buildia に変えた）']
  - [決めた日, '2026-12-08']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[PR #95](https://github.com/hrt-0522/application-creator/pull/95)・[PR #109](https://github.com/hrt-0522/application-creator/pull/109)・[Issue #94](https://github.com/hrt-0522/application-creator/issues/94)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

プロダクト名 Baton は、何をするものか分かりづらかった（人の指示、2026-12-08）。

{#decision}
## 決めたこと

表示名を Application Creator にする。識別子は、パッケージ `application_creator`、コマンドと配布名 `application-creator`、環境変数 `APPLICATION_CREATOR_`。GitHub のリポジトリも変えた。入口のラベルも `application-creator` にし、前の名前 `baton` も読む。古い launchd の受け口とキーチェーンの古い項目名も、移る間は読む。

{#alternatives}
## 選ばなかったもの

- 名前を変えない：分かりづらいまま
- プロダクト側の `docs/baton/`・`.baton/`・ラベル `baton` まで一度に変える：取り込んだリポジトリを壊すおそれがあるので後に回した

{#reasons}
## 理由

人が決めた。移る間は前の名前も読めば、動いているものを止めずに変えられる。

{#consequences}
## 影響

- 残りの名前替え（プロダクト側のフォルダ、Mac の baton-home、移行用の入口の削除）は [Issue #94](https://github.com/hrt-0522/application-creator/issues/94)
