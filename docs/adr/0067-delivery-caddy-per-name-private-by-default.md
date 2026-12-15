---
title: 'ADR 0067：配達は Caddy 1 つが名前で道を分け、既定で鍵をかけ、台帳から設定を作り直す'
kicker: BUILDIA · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-15（M23 の作り。人がカードで M23 を M21 より先に選んだ）']
  - [出典, '[基本設計書 11.10](../basic-design.md)・[Issue #250](https://github.com/hrt-0522/buildia/issues/250)・[ADR 0064](0064-software-factory-charter-profiles-delivery.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

ADR 0064 で、作ったアプリをすぐ使える配達を共通の目的にした。人は、デプロイの基盤を先に用意し、作ったら裏でマージから配達までしてすぐ URL が出る感じ（Amplify や Elastic Beanstalk）を勝ち筋と見ている。初めはお金のかからない手元の器（Mac の Colima の中）で作り、本物のサーバーとドメインはあとで人が決める。

{#decision}
## 決めたこと

- 配達 1 つ＝アプリのコンテナ 1 つ。main の配達は `<プロダクト>`、PR ごとの試しは `<プロダクト>-pr<番号>`
- 前に Caddy を 1 つ置き、名前（`<名前>.<ドメイン>`）で道を分ける。手元では `*.apps.localhost`（ブラウザが自分の機械に向ける名前）を使う
- 既定で鍵をかける。ブラウザは Basic 認証（利用者 `buildia`、合言葉は鍵）、プログラム（MCP など）は `Authorization: Bearer <鍵>`。鍵はアプリに渡さない。公開（鍵なし）は人の操作だけ
- Caddy の設定は、台帳（`<root>/delivery/deployments.json`）から毎回まるごと作り直して読ませる（`core/delivery.py` の `caddy_config`）。知らない名前は 404
- 柵：置ける数、コンテナごとのメモリと CPU（`Limits`）
- 形（`core/delivery.py`）と、コンテナや Caddy を動かすつなぎ（adapters）を分ける。載せ先が変わっても形はそのまま（ADR 0036）

{#alternatives}
## 選ばなかったもの

- アプリごとにポートを開ける：URL が覚えにくく、鍵をアプリごとに作ることになる
- 道を名前ではなくパス（`/apps/<名前>/`）で分ける：アプリが根（`/`）にいる前提の作りが壊れる
- Caddy の設定を差分で足し引きする：手で足した道や消し忘れが残る。台帳から作り直せば、台帳だけが正本になる
- 既定で公開にする：作りかけのアプリや鍵の無い MCP が外から使える
- Traefik や nginx：Caddy は設定を JSON でまるごと読み込め、Basic 認証と HTTPS の証明書を自分で扱える。道具が 1 つで済む

{#reasons}
## 理由

名前の道は、PR ごとの試しの場所を作って消すのが台帳の 1 行で済む。既定で鍵なので、作ったものを人が見る前に外に出さない。台帳から作り直すので、片付けの漏れが起きない。

{#consequences}
## 影響

- 型に、動かすための Dockerfile とポートと生きているかを見る道が要る（#251）
- 手元の配達先（Docker と Caddy）を adapters に足す（#252）。本物の配達の場所・ドメイン・トンネル・HTTPS は、人に確かめてから足す
- 鍵は台帳に平文で置く（Caddy の Bearer の照合に要る）。台帳は持ち主だけが読める権限にする
