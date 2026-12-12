---
title: 'ADR 0017：AWS には公式の AWS Emulator を使い、AWS を使うタスクでだけ起動する'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-16'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-16']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 9.4](../basic-design.md#sandbox)・[スパイクの結果](https://github.com/hrt-0522/application-creator/blob/main/notes/spikes.md)・[PR #28](https://github.com/hrt-0522/application-creator/pull/28)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

プロダクトが AWS を使うとき、テストで本物の AWS を使うと、お金・権限・後片付けの問題が出る。

{#decision}
## 決めたこと

AWS 公式の AWS Emulator を使う。コンテナの中で 1 つずつ起動し、`/__admin/health` で待ち、利用データの送信を止める。AWS を使うタスクのコンテナでだけ起動する。

{#alternatives}
## 選ばなかったもの

- 本物の AWS で試す：お金がかかり、サンドボックスに本物の認証情報が要る
- ほかのエミュレーター：人が公式のものを使いたいと決めた

{#reasons}
## 理由

スパイク 2 で、arm64 のコンテナで 0.5 秒で起動し、S3・DynamoDB・SQS が使えた。未実装の操作は 501 で見分けられる。

{#consequences}
## 影響

- 未実装の操作は、フィンガープリントで「エミュレーター未対応」として見分ける
- 版は SHA-256 で固定する（[ADR 0047](0047-pin-images-by-digest.md)）
