---
title: 'ADR 0041：OTel Collector を常駐させ、Mac 側のポートは 14318 にする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[観測の設計](../observability.md#store)・[PR #138](https://github.com/hrt-0522/application-creator/pull/138)・[PR #155](https://github.com/hrt-0522/application-creator/pull/155)・[Issue #139](https://github.com/hrt-0522/application-creator/issues/139)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Collector を常駐させると、8GB の Mac のメモリを使う。また、Mac の `127.0.0.1:4318` は、別の道具がすでに使っていた。

{#decision}
## 決めたこと

Mac で測った Collector のメモリは最大 115MiB で、上限 256MiB で常駐させる。Collector のイメージはダイジェストで固定する。Mac 側のポートは 14318 にする。役のコンテナからは、Docker のネットワークの中の `collector:4318` に送る。起きたかの確かめは 2xx だけを成功にする。

{#alternatives}
## 選ばなかったもの

- 4318 のまま：ほかの道具とぶつかり、記録が混ざる
- 使うときだけ起こす：記録が抜ける

{#reasons}
## 理由

測った値なら、常駐させても 8GB の Mac に収まる。

{#consequences}
## 影響

- ポートを変えたら、観測の設計と運用の手順も直す
