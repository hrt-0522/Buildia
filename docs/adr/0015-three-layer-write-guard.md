---
title: 'ADR 0015：書いてよい場所を OS・道具・差分の 3 重で守る'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 6 節](../basic-design.md#roles)・[スパイクの結果](https://github.com/hrt-0522/application-creator/blob/main/notes/spikes.md)・[PR #12](https://github.com/hrt-0522/application-creator/pull/12)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

役ごとに書いてよい場所を決めている（たとえば実装役はテストを書き換えない）。スパイク 1 で、Agent SDK のフックは Write ツールしか止めず、Bash からは素通りできると分かった。

{#decision}
## 決めたこと

3 重に守る。OS の側：書いてはいけないフォルダを、作業ツリーの上に読み取り専用で重ねてマウントする。道具の側：役ごとに使える道具を絞り、Write と Edit はフックでも確かめる。差分の側：PR を出す前に、ランナーが差分のファイルの一覧を検査する。最後の決め手は差分の検査。

{#alternatives}
## 選ばなかったもの

- フックだけで守る：Bash から書ける
- 差分の検査だけで守る：範囲の外への書き込みに気づくのが遅れ、やり直しが増える

{#reasons}
## 理由

どの 1 つが破れても、ほかで止まる。差分の検査はプログラムなので、確実に合否を決められる。

{#consequences}
## 影響

- 範囲の外の変更は捨てて、同じ役をやり直す
- エージェントはふつうのユーザーで動かす
