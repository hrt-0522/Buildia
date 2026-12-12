---
title: 'ADR 0016：エージェントのコンテナに GitHub の書き込み権限と本物の AWS の認証情報を渡さない'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 2・9 節](../basic-design.md#sandbox)・[セキュリティ](../security.md)']
  - [一部の置き換え, '[ADR 0060](0060-agent-runs-in-claude-code-cloud.md)：クラウドのセッションで動く役は GitHub に push できる。守りを「書けても main と合否に届かない」に変えた']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

エージェントはコンテナの中で、外から来た文（Issue・CI のログ・Web のページ）を読む。そこに指示を混ぜられると、エージェントが権限を悪用するおそれがある。

{#decision}
## 決めたこと

GitHub への書き込み（push・PR・マージ・リポジトリの作成）はコンテナの外のランナーだけがする。コンテナには GitHub の権限を渡さない。ランナーはコンテナを起こすときに AWS の認証情報の環境変数（`AWS_ACCESS_KEY_ID` など）を必ず消す。コンテナに渡す秘密は Claude のトークンだけ。

{#alternatives}
## 選ばなかったもの

- コンテナに PAT を渡してエージェントに push させる：乗っ取られたときに main やほかのリポジトリを壊せる

{#reasons}
## 理由

要件の「絶対に守ること」。権限を持たなければ、乗っ取られても書き込めない。AWS は、本物の認証情報があるとエミュレーターがすべて 403 になる（スパイク 2）ことも理由になった。

{#consequences}
## 影響

- main に書けるのはランナーだけ（[ADR 0025](0025-runner-is-merge-gate.md)）
- 通信先も絞る（[ADR 0046](0046-egress-proxy-allowlist.md)）
