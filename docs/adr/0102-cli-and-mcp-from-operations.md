---
title: 'ADR 0102：CLI のコマンドと MCP の道具は、OpenAPI の操作 1 つから 1 つずつ作る'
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

M18（#171）で、画面以外の入口として CLI と MCP を作る。どちらも [0100](0100-thin-clients-from-openapi.md) の薄い客を使う。決めることは、コマンドと道具をどう切るか、鍵をどう渡すか、どこまでの範囲を出すか。

MCP の道具の作り方には、2 つの流れがある。

- API の操作 1 つを道具 1 つにする
- 仕事の流れでまとめた、少ない道具にする（Block の MCP の設計の手引き。道具が多いと、モデルが選び間違える）

{#decision}
## 決めたこと

**CLI**

- コマンドは `application-creator <operation_id の _ を - にしたもの>`（例：`list-products`、`create-product`、`update-product-settings`）。全部の操作を出す。外すのは、ブラウザのクッキーのための `create_session`・`delete_session` だけ
- 道の引数（`{product}` など）は、道に出る順の位置の引数。問い合わせの引数と送る中身の項目は `--名前`。送る中身をまるごと渡すときは `--body '<JSON>'` か `--body @ファイル`
- 答えは JSON（標準出力）。失敗は Problem Details を標準エラーに出す。終わりのコード：0 うまくいった、1 使い方の誤り、2 API が断った（4xx）、3 サーバーの失敗・つながらない
- 一覧の操作は `--all` で最後のページまで読む。知らせの流れ（`stream-events`）は、届いた行をそのまま出し続ける
- つなぎ先は `APPLICATION_CREATOR_URL`（既定 `http://127.0.0.1:8765`）。鍵は `APPLICATION_CREATOR_KEY`、無ければ macOS のキーチェーン（サービス名 `application-creator`、アカウント名は入口の名前 `cli`）

**MCP**

- 手元の stdio の MCP サーバー（`python -m application_creator.client.mcp`）。Claude Code などが子のプロセスとして起こす
- 道具は API の操作 1 つに 1 つ。名前は operation_id、説明は OpenAPI の説明、入力の型は道・問い合わせ・送る中身の型から作る
- 出すのは範囲が read と operate の操作だけ。admin の操作（本番の設定の採用・見送り・巻き戻し、鍵）は出さない。知らせの流れ（終わらない）と、ブラウザのための session の操作も出さない
- 道具には MCP の注記を付ける：読むだけの操作は `readOnlyHint`、書き換える操作は `readOnlyHint: false`、止める操作（`pause_product`）は `destructiveHint`
- 鍵は MCP の設定の環境変数 `APPLICATION_CREATOR_KEY`（入口 `mcp`、範囲 read・operate）。鍵は画面の「鍵」で作れる
- 失敗は、道具の結果を誤り（`isError`）にし、Problem Details の `code` と `detail` を中身に入れる。エージェントが `code` を見て次の手を選べるようにする

{#alternatives}
## 選ばなかったもの

- **仕事の流れでまとめた道具**（`products`・`interviews` などに `action` を持たせる）：道具の数は減るが、入力の型がゆるくなり、読む操作と書く操作が 1 つの道具に混ざる。選び間違いが評価で見えたら、ここに戻る
- **CLI を `<資源> <動詞>` の形にする**（Textbook Creator の形）：人には読みやすいが、操作と名前の対応を手で持つことになる。operation_id はもともと「CLI のコマンドの名前の元」と決めていた（docs/api.md の決まり）
- **リモートの HTTP の MCP**：claude.ai のコネクタから使えるが、外に出すことと OAuth 2.1 が要る。今はしない

{#reasons}
## 理由

- 操作 1 つ = コマンド 1 つ = 道具 1 つにすると、対応を手で持たなくてよい。API に足した操作は作り直すだけで出て、「全部出ている」「admin は MCP に出ない」をテストで確かめられる
- Claude Code は、つないだ MCP の道具が多いときに、道具を探して読み込む仕組み（tool search）を持つ。今の数（MCP に出すのは 30 ほど）なら、まとめるより、入力の型が正確な方が選び間違いが少ないと考えた（推測。評価の実験で確かめられる）
- admin を MCP に出さないのは、本番の設定を変えるのは人が決めること（要件定義書の約束、`tests/test_no_automatic_adoption.py`）だから。鍵の範囲でも断るが、道具の一覧にも出さない
- stdio にしたのは、使うのが同じ Mac の上の Claude Code だから。ネットワーク越しの MCP は OAuth 2.1 が要る（docs/api.md の「これから」）

{#consequences}
## 影響

- `application_creator.client.cli` と `application_creator.client.mcp`。`pyproject.toml` に `application-creator` のコマンドを足す
- テスト：全部の操作が CLI のコマンドになる、admin 以外が MCP の道具になる、admin が MCP に出ない。どちらも、作り物の置き場所で動かしたサーバーに本当に呼んで確かめる

出典：

- [#171](https://github.com/hrt-0522/application-creator/issues/171)
- Block, [Block's playbook for designing MCP servers](https://engineering.block.xyz/blog/blocks-playbook-for-designing-mcp-servers)
- Model Context Protocol の仕様（道具の注記 `readOnlyHint`・`destructiveHint`）
