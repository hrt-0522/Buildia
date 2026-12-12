---
title: 'ADR 0061：名前を Application Creator から Buildia に変える'
kicker: BUILDIA · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-12'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-12（人が名前の候補を見て Buildia を選んだ）']
  - [出典, '[Issue #211](https://github.com/hrt-0522/application-creator/issues/211)']
  - [置き換え, '[ADR 0032](0032-rename-to-application-creator.md) の名前（引き継ぎのやり方はそのまま使う）・[ADR 0059](0059-rename-local-folders.md) のフォルダの名前']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

Application Creator は、何をするものかは伝わるが、ただの説明で、名前として弱い。人がプロダクトの名前を考え直すと言った（2026-12-12）。App Foundry は商標（Genesys の APPFOUNDRY）や同じ名前の会社と重なり、Loomwork は同じ名前の小さな試作やパッケージが多かった。

{#decision}
## 決めたこと

名前を **Buildia**（ビルディア）にする。build から作った造語。識別子は、パッケージ・コマンド・配布名が `buildia`、環境変数が `BUILDIA_*`、launchd が `dev.buildia.jobs`・`dev.buildia.server`、イメージ・ネットワークが `buildia-*`、キーチェーンが `buildia-*`、Mac のフォルダが `~/Private/Tech/Dev/buildia`・`~/Private/Tech/Dev/buildia-home`、リポジトリが `hrt-0522/buildia`。

前の名前で置いたものは、[ADR 0032](0032-rename-to-application-creator.md) と同じやり方で引き継ぐ。

- 受け口：launchd は main を新しくしたあとも `python -m application_creator.jobs watch` を起こす。そこで `src/application_creator/jobs/` に入口だけを残し、見張りを新しい名前で置き直して古い登録を外す
- サーバー：置き直すとき、古い名前の plist も外す
- キーチェーン・CLI の鍵・環境変数 `APPLICATION_CREATOR_URL`/`KEY`：新しい名前が無ければ、古い名前を読む
- プロダクトのリポジトリ：ラベル `application-creator` と、Issue の古い印（`application-creator-slo:`・`application-creator-eval:`）も読む
- イメージ：古い `application-creator-*` も片付けの対象にする
- Mac のフォルダ：[ADR 0059](0059-rename-local-folders.md) と同じく、止めて `mv` し、中の絶対の道を直し、venv と plist を作り直す。古い道は読まない

決める前の記録（ADR・ふりかえり）の中の名前は書き換えない。そのときの事実だから。

{#alternatives}
## 選ばなかったもの

- App Foundry：商標の APPFOUNDRY（米国、ソフトウェアの区分）と、同じ名前のアプリ開発会社がある
- Loomwork：PyPI の名前が使われていて、同じ名前の AI エージェントの試作も多い
- 古い名前で読むのをやめ、Mac で入れ直す：人にコマンドを打ってもらうことになる（CLAUDE.md の約束に反する）

{#reasons}
## 理由

Buildia は、商標・PyPI・npm のどれにも重なりが見当たらなかった。同じ名前は分野の違うゲームだけ。作る（build）ものだと伝わり、短い。引き継ぎを ADR 0032 と同じにすれば、試したやり方で Mac を止めずに移せる。

{#consequences}
## 影響

- `src/application_creator/` と `src/baton/` は、受け口を移すためだけの入口になる。Mac の受け口がみな移ったら消してよい（[Issue #94](https://github.com/hrt-0522/application-creator/issues/94)）
- リポジトリの名前を変えると、GitHub は古い URL を新しい方へ転送する。文書の中の GitHub の URL は、名前を変えたあとに直す
- 観測の記録の形の URL（`SCHEMA_URL`）は、記録の形の印なので変えない
- Claude のプロジェクトで承認したフォルダも古い道なので、新しい道で承認し直す
