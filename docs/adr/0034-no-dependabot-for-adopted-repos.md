---
title: 'ADR 0034：取り込んだリポジトリでは、Dependabot を既定で扱わない'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-08'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-08']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 11.3・11.5](../basic-design.md#improvement)・[PR #106](https://github.com/hrt-0522/application-creator/pull/106)・[PR #132](https://github.com/hrt-0522/application-creator/pull/132)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

手持ちのリポジトリには、人がすでに依存の更新のやり方を決めていることがある。Application Creator が勝手に Dependabot の PR をマージしたり、設定を足したりすると、人の運用とぶつかる。

{#decision}
## 決めたこと

取り込んだリポジトリでは、Dependabot の PR を既定で扱わない（`product.json` で切り替えられる）。取り込んだリポジトリの機能では、土台役が `dependabot.yml` を足さない。

{#alternatives}
## 選ばなかったもの

- 作ったプロダクトと同じく扱う：人の運用とぶつかり、回り続けの元になる

{#reasons}
## 理由

取り込みは、人のリポジトリに入れてもらう立場。頼まれていないことはしない。

{#consequences}
## 影響

- 扱うかの切り替えを API から操作できるようにするのは [Issue #174](https://github.com/hrt-0522/application-creator/issues/174)
