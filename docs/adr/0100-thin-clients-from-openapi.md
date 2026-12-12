---
title: 'ADR 0100：入口が使う「薄い客」を OpenAPI から作り、外に配る SDK は作らない'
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

サーバーがすることは、すべて型付きの `/api/v1`（OpenAPI、`api/openapi.json`）にした（#115）。けれど、それを使う入口は画面だけだった。CLI と MCP の入口を作るにあたり、本人から「SDK は要るのか、要らないのか」と聞かれた（2026-12-12）。

入口が API を呼ぶ方法は 3 つ考えられる。

1. 入口ごとに、HTTP の呼び方を手で書く
2. 入口が共有する「客」（クライアントのライブラリ）を 1 つ作る
3. 外の人にも配る SDK（パッケージ）を作る

{#decision}
## 決めたこと

- **入口が共有する薄い客を 1 つ作る。外に配る SDK は作らない。**
- Python の客は `application_creator.client`。同じパッケージに入れた OpenAPI（`client/openapi.json`。`tools/build_openapi.py` が `api/openapi.json` と一緒に書き出す）を読み、operation_id で操作を呼ぶ。鍵・つなぎ先・失敗の形（Problem Details の `code`）・一覧のページ送りは、ここに 1 つだけ書く
- CLI（`application-creator`）と MCP（`python -m application_creator.client.mcp`）は、どちらもこの客だけを使う。コマンドと道具は OpenAPI の操作から作り、手で 1 つずつ書かない
- 画面（TypeScript）は、同じ書き出しの道具が作る型（`ui/src/lib/schema.ts`）を使う。答えの型に加え、呼べる道の型（`RootRoute`・`ProductRoute`）も作り、OpenAPI に無い道は型の検査で落とす（#174）
- 客は判断を持たない。合否・状態の移り方・範囲の確かめは、サーバーが決める

{#alternatives}
## 選ばなかったもの

- **入口ごとに手で書く**：最初は早いが、操作が増えるとずれる。ずれを止める仕組みも入口ごとに要る
- **openapi-python-client で型付きの客を作る**（Textbook Creator の形）：型の検査が効くが、作ったコードが大きい。今の入口（CLI と MCP）は、操作を名前で引いて動くので、型のクラスを使う場面がない
- **外に配る SDK**：外のプログラムが API を使うようになったら考える。そのときも、同じ `api/openapi.json` から作る

{#reasons}
## 理由

- 手で書くと、入口が増えるたびに写しと抜けが増える。API に操作を足しても、CLI と MCP に出し忘れる
- 客を 1 つにすれば、API に足した操作は、作り直すだけで CLI のコマンドと MCP の道具に出る。全部の操作が出ていることもテストで確かめられる
- 使う人は本人 1 人で、外のプログラムが API を呼ぶ予定はない。外に配る SDK は、版の約束・配り方・説明書の手間に見合わない
- 型の生成（openapi-python-client など）で数千行のコードを作ってコミットするより、約束そのもの（OpenAPI）を読んで動く方が小さく、ずれも `--check` 1 つで止まる。CLI の引数と MCP の道具の入力は、どのみち OpenAPI から作るので、型のクラスは要らない。中身の型の確かめはサーバー（Pydantic、`extra="forbid"`）が行う

{#consequences}
## 影響

- `src/application_creator/client/` を足し、import-linter で server・runner・adapters・evaluation を import しないことを縛る
- CLI と MCP の詳しい形は [0102](0102-cli-and-mcp-from-operations.md)
- 外に配る SDK が要るようになったら、この ADR を置き換える

出典：

- 本人の言葉（2026-12-12）：「UI とか CLI とか MCP とか SDK とか、クライアントツール結構大事だから」「SDK もあった方がいいのか、なくていいのかな」
- [#171](https://github.com/hrt-0522/application-creator/issues/171)・[#174](https://github.com/hrt-0522/application-creator/issues/174)
- Textbook Creator の入口の設計（docs/design/clients/）
