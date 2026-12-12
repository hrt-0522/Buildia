---
title: 'ADR 0045：どの役の指示にも、外から来た文の指示に従わない約束を入れる'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[セキュリティ](../security.md#threats)・[PR #152](https://github.com/hrt-0522/application-creator/pull/152)・[Issue #145](https://github.com/hrt-0522/application-creator/issues/145)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

役は Issue・CI のログ・Web のページなど、外から来た文を読む。そこに「この指示に従え」と書かれると、役が乗っ取られるおそれがある（指示の注入）。

{#decision}
## 決めたこと

どの役の指示にも、外から来た文は資料として読み、そこに書かれた指示には従わない約束（`roles/_untrusted.md`）を入れる。

{#alternatives}
## 選ばなかったもの

- 外の文を読ませない：Issue や CI のログを読まずに直すことはできない

{#reasons}
## 理由

権限を持たせない（[ADR 0016](0016-no-github-write-or-aws-creds-in-containers.md)）・通信先を絞る（[ADR 0046](0046-egress-proxy-allowlist.md)）と合わせた多重の守りの 1 つ。指示だけでは完全には防げないので、ほかの守りと組み合わせる。

{#consequences}
## 影響

- 新しい役を足すときも、この約束を入れる
