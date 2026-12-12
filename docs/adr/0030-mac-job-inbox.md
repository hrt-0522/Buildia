---
title: 'ADR 0030：Mac で動かすものは、つないだフォルダに依頼を置き、常駐の見張りが動かす（Mac の受け口）'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-17'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-17']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[PR #46](https://github.com/hrt-0522/application-creator/pull/46)・[PR #57](https://github.com/hrt-0522/application-creator/pull/57)・[PR #73](https://github.com/hrt-0522/application-creator/pull/73)・[運用の手順](../operations.md#rules)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Colima・キーチェーン・本物の役など、Mac でしか動かせないものがある。Claude はクラウドで動くので、人にコマンドを打ってもらうことになり、人の手間と写し間違いが出る。

{#decision}
## 決めたこと

Mac の受け口（`python -m application_creator.jobs`、launchd で常駐）を置く。接続済みのフォルダの `runs/jobs/<ID>.json` に依頼を置くと、見張りが動かす。依頼は `update`（main の最新にする）と `try`（`tools/try_*.py` を動かす）。結果は `runs/<ID>.log` と `runs/jobs/done/<ID>.json`。止める印で止められる。

{#alternatives}
## 選ばなかったもの

- 人にコマンドを打ってもらい、出力を写してもらう：手間がかかり、写し間違える
- Mac で SSH などを開けてクラウドから入る：守りが弱くなる

{#reasons}
## 理由

決まった依頼だけを動かすので、何でも動かせる入口にならない。結果がファイルに残るので、人に写してもらわなくてよい。

{#consequences}
## 影響

- 人に頼むのは、見張りが止まっているときと最初の設置だけ
- 見張りが止まっていないかを `runs/jobs/status.json` で見る
