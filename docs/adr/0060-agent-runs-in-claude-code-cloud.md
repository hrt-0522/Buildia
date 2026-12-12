---
title: 'ADR 0060：役（エージェント）の実行を Claude Code のクラウドのセッションに移す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-12'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-12（人が提案を見て「M19 を進める」を選んだ）']
  - [出典, '[基本設計書 2・8.2・9.5・10.3 節](../basic-design.md#sandbox)・[セキュリティ](../security.md)・[段 M19 #191](https://github.com/hrt-0522/application-creator/issues/191)・[試し #192](https://github.com/hrt-0522/application-creator/issues/192)']
  - [置き換え, '[ADR 0016](0016-no-github-write-or-aws-creds-in-containers.md) の「GitHub の書き込み権限を渡さない」の一部（AWS の認証情報の決まりはそのまま）']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

役は Mac（MacBook Air、メモリ 8GB）の Colima のコンテナで動く。同時に 2 つまでしか動かせず、Mac の蓋を閉じると止まる。ディスクも Docker のイメージで埋まりやすい。

Claude Code には、クラウドの VM で 1 つのセッションを動かす仕組みがある。プランの利用枠で動き、VM の別料金は無い。VM は 1 つごとに約 4 vCPU・16GB・30GB で、Docker も入っている。予定タスク（routine）の API（`/fire`）で、プログラムから起こせる。

ただし、クラウドのセッションは GitHub に push できる。押せる枝を GitHub の側で絞らない。だから ADR 0016 の「役は GitHub に書けない」は、クラウドでは保てない。

{#decision}
## 決めたこと

- 役の 1 回の実行を、クラウドのセッション 1 つにする（1 エージェント = 1 タスクのまま）。ランナーの `Executor` に `CloudSessionExecutor` を足し、`DockerExecutor` と並べる。どちらで動かすかは設定で選ぶ
- 流れ：ランナーが指示書を枝 `ac/task-<ID>` に push する → 役ごとの予定タスクを `/fire` で起こす（渡すのは ID だけ）→ セッションが変更・`result.json`・記録を枝 `claude/<ID>` に push する → ランナーが差分の範囲と `result.json` の形を検査し、テスト先行の関門と CI で合否を決める → ランナーがマージする
- 合否とマージは今までどおりプログラムが決める。セッションは PR を作らず、マージもしない
- 守りを「書けない」から「書けても main と合否に届かない」に変える：
  - ランナーを GitHub App にする。main はルールセットで「PR だけ・App のチェックが緑のときだけ・誰も飛ばせない」にする。`ac/task-*` を書けるのは App だけにする
  - ランナーは、指示書の枝がランナーの書いたコミットのままかを確かめる。違えば、その実行を捨てる
- 柵：起こすのは 1 時間に 10 回まで・同時に 3 つまで・1 回 60 分で時間切れ。プランの利用のクレジット（超えた分の支払い）は入れない。止めるスイッチ（`paused.json`）と予定タスクの鍵を消すことで、すぐ止められる
- サーバー・状態・Collector・評価の採点は Mac に残す

{#alternatives}
## 選ばなかったもの

- Mac のまま（Colima）：同時 2 つ・蓋を閉じると止まる・ディスクの問題が残る。Mac の道は残し、比べる（#200）
- Application Creator 全体を Cloud Run に載せる：別の料金とアカウントの運用が要る。人が「まだしない」と決めた（#202）
- `claude --cloud` を Mac のランナーから呼ぶ：端末の無いプログラムからは動かない（「interactive terminal が要る」、#192 の試し 2 回め）
- 自前の環境（self-hosted）：Team と Enterprise だけ
- Claude Managed Agents：API の従量の料金（セッションの時間とトークン）になり、プランの枠で動かない

{#reasons}
## 理由

- 同時に動かせる数と、Mac に頼らないことの両方が増える。料金はプランの枠のまま
- 試しで、往復（34〜51 秒で結果の枝）・`result.json` の形・書いてよい場所の外を変えないこと・クラウドでの Docker が確かめられた（#192）
- 「合否はエージェントに判断させない」と「main に入るのは CI が通ったものだけ」は、ルールセットとランナーの検査で守れる。役が push できても、main と合否には届かない

{#consequences}
## 影響

- 基本設計書に、クラウドの道（9.5・10.3）と同時の数（8.2）を足した。脅威モデルに T17 を足した
- 予定タスクの鍵は人が claude.ai の画面で作り、Mac のキーチェーン `application-creator-cloud-routine` に置く
- クラウドの環境は「Application Creator」（Limited・パッケージの置き場だけ）。AWS Emulator を取る `downloads.aws.com` を許可に足す。Docker Hub からは匿名で取らない（回数の上限に当たる）。役のイメージは ghcr.io に置く（#197）
- 観測：セッションの OTel は Mac の外から届く Collector が要る。それまでは `result.json` と枝の記録で追う（#198）
- `/fire` は研究プレビュー。形が変わったら試し（`tools/try_cloud.py`）で見つける
