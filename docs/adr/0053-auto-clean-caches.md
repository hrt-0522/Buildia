---
title: 'ADR 0053：消してよいキャッシュは自動で消し、空きを Mac に返す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-11'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-11']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[運用の手順](../operations.md#trouble)・[PR #53](https://github.com/hrt-0522/application-creator/pull/53)・[PR #56](https://github.com/hrt-0522/application-creator/pull/56)・[PR #176](https://github.com/hrt-0522/application-creator/pull/176)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Mac のディスクは小さい。Docker のイメージとビルドのキャッシュが溜まり、2026-11-26 にはディスクが満杯になって止まった。人に片付けを頼むと、人の手間になる。

{#decision}
## 決めたこと

ランナーが起きるときに、古い Application Creator のイメージと古いビルドのキャッシュを消し、空きを Mac に返す（fstrim）。消してよいものだけを消す。人の決定（2026-12-12）：消してよいキャッシュは自動で消す。

{#alternatives}
## 選ばなかったもの

- 人が気づいたら消す：満杯になるまで気づかない
- 何でも消す：作り直しに時間がかかる、ほかのアプリのものまで消す

{#reasons}
## 理由

消してよいものの範囲が決まっていれば、プログラムが安全に消せる。

{#consequences}
## 影響

- ディスクの空きが少ないときは、コンテナを起こさずに待つ（[ADR 0033](0033-loop-stop-safety.md)）
- 片付けの道具 `try_cleanup.py` も残す
