---
title: 'ADR 0038：コードを変えた PR は、対応する文書も同じ PR で直す（文書の鮮度の CI）'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[文書の一覧](../documents.md#rules)・[PR #128](https://github.com/hrt-0522/application-creator/pull/128)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

コードを変えても文書を直し忘れると、文書が古くなる。人も AI も古い文書を信じて誤る。

{#decision}
## 決めたこと

コードを変えた PR は、対応する文書も同じ PR で直す。構成なら基本設計書、振る舞いなら `docs/*.md` のどれか、開発の決まりなら CLAUDE.md か文書の一覧。CI が `tools/check_docs_freshness.py` で確かめる。直さなくてよいときは、PR の本文に `文書の変更なし：<理由>` を 1 行書く。

{#alternatives}
## 選ばなかったもの

- 人や AI の注意に任せる：忘れる
- 文書を定期的に見直す：古い間に誤りが起きる

{#reasons}
## 理由

変えたその PR で直せば、いつも最新になる。理由を書けば通せるので、意味のない直しを強いない。

{#consequences}
## 影響

- プロダクトのひな形にも同じ検査を入れた
