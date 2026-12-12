---
title: 'ADR 0047：役の土台のイメージと AWS Emulator の版を、ダイジェストと SHA-256 で固定する'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[依存とライセンス](../dependencies.md)・[PR #154](https://github.com/hrt-0522/application-creator/pull/154)・[Issue #146](https://github.com/hrt-0522/application-creator/issues/146)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

土台のイメージをタグだけで指すと、同じタグの中身が変わったときに、知らないうちに違うものが入る（供給の連鎖の攻撃や、壊れた更新）。

{#decision}
## 決めたこと

役の土台のイメージはダイジェストで固定する。AWS Emulator は版と SHA-256 を固定する。更新は Dependabot か人の PR で、差分として見えるようにする。

{#alternatives}
## 選ばなかったもの

- タグだけで指す：中身が黙って変わる

{#reasons}
## 理由

固定すれば、同じコミットからは同じものができる。変わるときは PR に出る。

{#consequences}
## 影響

- 版を上げるには PR が要る。AWS Emulator の版の一覧はこのコンテナからは届かないので、Mac から調べる
