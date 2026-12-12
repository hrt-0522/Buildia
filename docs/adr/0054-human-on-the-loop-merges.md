---
title: 'ADR 0054：Human on the Loop：Application Creator 自身の PR は、CI が通れば Claude の判断でマージする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Application Creator 自身の開発で、PR ごとに人の確認を待つと進みが止まる。

{#decision}
## 決めたこと

人の方針（2026-12-08・2026-12-10）：マージする・しないは Claude が決める。基本は Human on the Loop。CI が通った自分の PR はマージしてよい。進め方も Claude が決めて進め、結果を報告する。人に聞くのは、元に戻せないこと（本番・消すこと・外へ送ること）と、人の目的が変わる選択だけ。

{#alternatives}
## 選ばなかったもの

- PR ごとに人が見る（Human in the Loop）：人を待って止まる

{#reasons}
## 理由

合否は CI が決める約束があるので、人がマージの度に見なくても質は守れる。人は ADR や記録をあとから読んで方向を直せる。

{#consequences}
## 影響

- 設計の判断は、人があとから読めるように ADR に残す（[ADR 0058](0058-adr-for-every-decision.md)）
