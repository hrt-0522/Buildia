---
title: 'ADR 0031：Dependabot の PR は CI が通ればマージし、落ちたら改善項目にする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-18'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-18']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[基本設計書 11.1](../basic-design.md#improvement)・[PR #65](https://github.com/hrt-0522/application-creator/pull/65)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

依存の更新はたくさん来る。人が 1 本ずつ見ると、人の手間が増えて止まる。

{#decision}
## 決めたこと

Application Creator が作ったプロダクトでは、Dependabot の PR を、CI が通ればランナーがマージする。落ちたら改善項目にして、直しの流れに入れる。

{#alternatives}
## 選ばなかったもの

- 人がすべて見る：止まる
- Dependabot を使わない：依存が古くなり、セキュリティの直しが遅れる

{#reasons}
## 理由

CI が合否を決める約束のままで、依存の更新を自動にできる。

{#consequences}
## 影響

- 2026-11-26 に、Dependabot の PR とその直しで CI が回り続けた。これを受けて、回り続けない仕組みを足した（[ADR 0033](0033-loop-stop-safety.md)）。取り込んだリポジトリでは既定で扱わない（[ADR 0034](0034-no-dependabot-for-adopted-repos.md)）
