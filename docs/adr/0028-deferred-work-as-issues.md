---
title: 'ADR 0028：後の段に回すことは、回すと決めたその場で Issue にする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[PR #18](https://github.com/hrt-0522/application-creator/pull/18)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

PR の説明に「後でやる」と書くだけだと、忘れられる。

{#decision}
## 決めたこと

後に回すと決めたら、その場で Issue（ラベル `後回し`）を作る。本文に、理由・完了の条件・回した先の段を書き、回した先の段の Issue にもコメントでつなぐ。段の Issue は、回されてきた Issue を片付けてから閉じる。

{#alternatives}
## 選ばなかったもの

- PR の説明に書くだけ：探せず、段を閉じるときに漏れる

{#reasons}
## 理由

回した先の段を閉じる条件に入れれば、漏れない。

{#consequences}
## 影響

- 段を閉じる前に、回されてきた Issue を確かめる手間が増える
