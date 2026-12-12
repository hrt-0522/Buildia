---
title: 'ADR 0058：設計の判断をしたら、その場で ADR を 1 枚書く'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-12'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-12']
  - [書いた日, '2026-12-12']
  - [出典, '[ADR の一覧](README.md)・[Issue #179](https://github.com/hrt-0522/application-creator/issues/179)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

これまでの設計の判断は、基本設計書の「決めたこと」の表（D1〜D11）と、PR の説明や作業のメモに散らばっていた。人は、あとで判断をまとめて読み返したい（人の指示、2026-12-12）。

{#decision}
## 決めたこと

設計の判断をしたら、その判断を入れる PR で `docs/adr/NNNN-<名前>.md` を 1 枚足す。見出しは 背景・決めたこと・選ばなかったもの・理由・影響。前置きに状態（proposed・accepted・superseded）と決めた日を書く。書いたら消さない。変えるときは新しい 1 枚を足し、古い方を superseded にする。一覧は `docs/adr/README.md`。形はテストが確かめる。これまでの判断は 0001〜0058 に書き起こした。

{#alternatives}
## 選ばなかったもの

- 基本設計書の表だけで持つ：1 行では背景や選ばなかった案が残らない
- PR の説明に書くだけ：探せない

{#reasons}
## 理由

1 枚に 1 つの判断を決まった見出しで書けば、あとから読む人が、なぜそうしたかを追える。プロダクトの ADR（`docs/design/adr/`）と同じ見出しにして、書き方をそろえた。

{#consequences}
## 影響

- 基本設計書の表は残し、新しい判断は ADR に書く
- 番号の 0100 から先は、画面・CLI・MCP の作業が使う
