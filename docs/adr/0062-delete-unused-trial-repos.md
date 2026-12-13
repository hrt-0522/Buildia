---
title: 'ADR 0062：使っていない試しのアプリの GitHub リポジトリを自動で消す'
kicker: BUILDIA · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-13'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-13（人が決定カードで「今後も自動で消す」を選んだ）']
  - [出典, '[Issue #223](https://github.com/hrt-0522/Buildia/issues/223)']
  - [置き換え, '[ADR 0107](0107-retention.md) の「試しのアプリの GitHub のリポジトリは消さない」']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

M8 の確かめ（`tools/try_service.py`）は、動かすたびに GitHub に `baton-trial-service-<日時>` の private のリポジトリを 1 つ作る。[ADR 0107](0107-retention.md) では、古い試しのアプリを手元の `removed/` へ移すだけで、GitHub のリポジトリは人に頼まれたときだけ消す決まりにした。そのため、どこからも使われていない試しのリポジトリが GitHub に溜まった（2026-12-13 に 8 件あり、うち 5 件は使われていなかった）。人は「不要なリポジトリをなぜ毎回消さないのか」と聞き、今後は自動で消すと決めた。

{#decision}
## 決めたこと

- `try_service.py` は、fleet を止めて試しのアプリを `removed/` へ移したあと、GitHub にある自分の private の `baton-trial-service-<日時>` のうち、常駐に登録されていない（`products/` に無い）ものを消す（`try_delete_repos.sweep`）
- 消す前に、名前の形・持ち主が自分であること・private であることを 1 件ずつ確かめる。ほかのリポジトリには触らない
- 消した結果は `runs/M8-try/checks.json` の `deleted_trial_repos` に残す。GitHub に届かないときは、消さずに理由を残し、設置は続ける
- service 以外の試し（`baton-trial-feature-…` など）は、別の確かめが使っている途中かもしれないので自動では消さない。これまで通り `try_delete_repos.py` に名前を渡して消す

{#alternatives}
## 選ばなかったもの

- 受け口の片付け（6 時間ごと、`jobs/housekeeping.py`）で消す：fleet が動いている間は、登録したばかりのアプリとの食い違いが起きうる。fleet を止めて登録を見る `try_service.py` の中なら、確かに使っていないものだけを選べる
- `removed/` に移したものだけを消す：手で消したり移す前に止まったりした分が残る。登録に無いものを GitHub の一覧から探す方が漏れない
- `removed/` の 30 日に合わせて消す：試しのリポジトリは中身が作り直せるもので、残す理由が無い

{#reasons}
## 理由

- 試しのリポジトリは確かめのためだけのもので、登録から外れたら誰も使わない。人が毎回頼む手間をなくす
- 決まった手順なのでプログラムに任せる（要件定義書の約束）。消すと戻せないので、名前の形・持ち主・private の 3 つで縛る

{#consequences}
## 影響

- 常駐を作り直すたびに、登録に無い M8 の試しのリポジトリが消える。消したリポジトリは戻せない
- PAT にリポジトリを消す権限（delete_repo）が要る。無ければ「消せなかった」と残り、設置は続く
