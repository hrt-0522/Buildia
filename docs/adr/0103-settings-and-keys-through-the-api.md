---
title: 'ADR 0103：画面でしか変えられなかった設定と鍵も、API の操作にする'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-12'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-12']
  - [書いた日, '2026-12-12']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

決まりでは「入口は API だけを使う。画面でしかできない操作を作らない」（docs/api.md）。けれど、次の 2 つは API に無かった。

- プロダクトの設定：基本設計書 11.3 に「Dependabot の PR を扱うか（`product.json` の `dependabot`）は画面で入れられる」とあるのに、画面にも API にも無かった。1 日の上限（`daily_limit`）も同じで、変える道が無かった
- 鍵を作る・取り消す：受け口の CLI（`python -m application_creator.server keys`）だけで、API に無かった。CLI と MCP の鍵を出すたびに、受け口に頼む必要があった

{#decision}
## 決めたこと

- **設定**：`GET /api/v1/products/{product}/settings`（read）と `PATCH /api/v1/products/{product}/settings`（operate）。変えてよいのは、題・`dependabot`・`daily_limit`（0〜100）だけ。送った項目だけを変え、知らない項目は断る。書き換えは操作の記録に残る
- 変えた設定は、ランナーを起こし直さなくても、ランナーが次に入口（Issue と Dependabot の PR）を見る前に読み直す
- 1 つだけ見る形（`serve --home`）には `product.json` が無いので、読めるが変えられない（409）
- **鍵**：`GET /api/v1/keys`・`POST /api/v1/keys`・`DELETE /api/v1/keys/{key_id}`。範囲は admin だけ。鍵そのものは、作ったときの答えに一度だけ入る。一覧にはハッシュも出さない
- 今使っている鍵は、API からは取り消せない（409）。取り消すと、その入口から入れなくなるため。受け口の CLI でなら取り消せる
- 画面が呼ぶ道は、OpenAPI から作った型（`RootRoute`・`ProductRoute`）だけにし、無い道は型の検査で落とす。fetch を呼んでよいのは `ui/src/lib/api.ts` だけにし、テストで確かめる（`tests/server/test_ui_uses_only_the_api.py`）

{#alternatives}
## 選ばなかったもの

- **鍵の操作は API にしない**（今までの形）：受け口にいちいち頼むことになり、画面から入口を増やせない
- **設定を変えたらランナーを起こし直す**：確実だが、動いているタスクの切れ目を待つ仕組みが要る。設定が効くのは入口を見るときだけなので、そこで読み直せば足りる

{#reasons}
## 理由

- 設定を変える道が文書にしか無いのは、文書と実体のずれ。CLI と MCP から変えられないと、入口を分けた意味が無い
- 鍵を API にすると、画面から CLI と MCP の鍵を出せる。人にコマンドを打ってもらわなくて済む（CLAUDE.md の約束）
- 鍵を出すのは強い操作なので、admin の範囲に限る。MCP には admin を出さない（[0102](0102-cli-and-mcp-from-operations.md)）ので、エージェントが自分で鍵を増やすことはできない

{#consequences}
## 影響

- 先に落ちたテスト：`tests/server/test_settings_api.py`・`tests/server/test_keys_api.py`・`tests/runner/test_safety.py` の読み直し・`tests/server/test_ui_uses_only_the_api.py`（ランナーのログの画面が fetch を直に呼んでいたのを見つけた）
- 画面の「設定」「鍵」は #173 で作る

出典：

- [#174](https://github.com/hrt-0522/application-creator/issues/174)
- 本人の言葉（2026-12-11）：「UI からだけじゃなくて、他からも操作できるようにしないと意味ない」
