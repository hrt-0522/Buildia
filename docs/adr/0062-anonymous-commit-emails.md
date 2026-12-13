---
title: 'ADR 0062：コミットのメールアドレスを noreply に限り、CI で確かめる'
kicker: BUILDIA · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-13'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-13（人がリポジトリの公開に備えて、コミットのメールアドレスを匿名にすると決めた）']
  - [出典, '[Issue #225](https://github.com/hrt-0522/buildia/issues/225)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

人は、このリポジトリをそのうち公開すると決めた。公開すると、コミットの作者と記録者のメールアドレスを誰でも読める。履歴を書き換えて消すのは、強い push が要り、元に戻しにくい。

2026-12-13 に、すべてのブランチの履歴（333 コミット）を調べた。作者と記録者は、すべて noreply の住所だった（人の `77101897+hrt-0522@users.noreply.github.com`、GitHub の `noreply@github.com`、Claude の `noreply@anthropic.com`、dependabot）。秘密の検査（gitleaks）も、履歴と今のファイルの両方で何も見つけなかった。

{#decision}
## 決めたこと

- コミットのメールアドレスは、作者も記録者も、`*@users.noreply.github.com`・`noreply@github.com`・`noreply@anthropic.com` のどれかに限る
- CI が PR ごとに、向け先から PR の先頭までのコミットを `tools/check_commit_emails.py` で確かめ、ほかの形があれば落とす
- 履歴は書き換えない。今の履歴はすでに条件を満たしている

{#alternatives}
## 選ばなかったもの

- 人の手元の git の設定だけに頼る：設定が変わったり、別の機械でコミットしたりしたときに気づけない
- GitHub の設定（メールアドレスを出す push を止める）だけに頼る：人のアカウントの設定で、リポジトリからは確かめられない。Claude や dependabot のコミットは対象外
- main への push でも確かめる：main には PR からしか入らないので、PR で確かめれば足りる。CI の時間も増やさない

{#reasons}
## 理由

PR はマージの前に必ず CI を通るので、そこで止めれば履歴に本当のアドレスが入らない。調べるのは git log 1 回だけで、CI の時間はほとんど増えない。

{#consequences}
## 影響

- 新しい機械でコミットするときは、`git config user.email 77101897+hrt-0522@users.noreply.github.com` を先にする。忘れたら CI が落ちるので、コミットを作り直す
- 別の仲間やボットが加わり、許していない形の noreply を使うときは、`tools/check_commit_emails.py` の許す形に足す
- Buildia が作らせるプロダクトのコミット（`buildia@localhost`・`runner@buildia.invalid`）は、プロダクトのリポジトリに入る。人のアドレスではないので、そのままにする
