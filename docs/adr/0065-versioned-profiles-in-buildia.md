---
title: 'ADR 0065：型（プロファイル）は Buildia の本体に版つきで置き、憲章のすべての約束に確かめ方を書かせる'
kicker: BUILDIA · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-14'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-14（M20 の作り。ADR 0064 の方針を形にした）']
  - [出典, '[基本設計書 11.9](../basic-design.md)・[憲章](../charter.md)・[Issue #238](https://github.com/hrt-0522/buildia/issues/238)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

ADR 0064 で、種類と言語ごとの作り方を「型」にすると決めた。型をどこに置き、どう変え、憲章とどうつなぐかを決める必要がある。

{#decision}
## 決めたこと

- 型は Buildia の本体（`src/buildia/profiles/<名前>/v<版>/`）に置く。中身は `profile.json`・`rules.md`・`Dockerfile`・`template/`
- 一度使った版は書き換えない。台帳（`profiles.lock.json`）に中身の SHA-256 を持ち、テストが書き換えを見つける。直すときは新しい版を作る（評価の問題のセットと同じ。ADR 0049）
- `profile.json` の `charter` に、憲章のすべての約束の確かめ方（`buildia`・`command`・`not_applicable`）を書く。抜けと、許していない `not_applicable` は、モデルの検査で落とす
- ひな形は、写しただけで型のコマンドと憲章のコマンドがすべて通ることを、Buildia のテストで確かめる
- プロダクトは `project.json` の `profile` に `<名前>@v<版>` を書く

{#alternatives}
## 選ばなかったもの

- 型ごとに別のリポジトリ（GitHub のテンプレートのリポジトリ）を持つ：版と台帳とテストが Buildia と別れ、評価で比べにくい。Buildia の CI でひな形が動くことを確かめられない
- 型を書き換えて使う（版を付けない）：前に作ったプロダクトがどの決まりで作られたか分からなくなり、評価の比べも崩れる
- 憲章の確かめ方を型に任せる（書かなくてもよい）：文章だけの約束が残り、合否をプログラムが決める約束を守れない

{#reasons}
## 理由

型は品質の約束そのもの。版で固め、Buildia の CI で動くことを確かめ、評価の器で版どうしを比べられる形にすると、型を良くしたことを点で示せる。

{#consequences}
## 影響

- 型のひな形は ruff と mypy の対象から外し、`tests/core/test_profile_templates.py` がひな形自身の設定で検査する（uv で依存を入れるので、ネットワークが要る）
- `schemas/profile.schema.json` を足した
- 型を足す・直すときは、新しい版のフォルダと台帳の行を同じ PR で足す
