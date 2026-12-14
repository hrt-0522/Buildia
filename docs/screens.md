---
title: 画面設計書
kicker: BUILDIA · 画面設計書
lead: 人が触る入口（画面・CLI・MCP）の形。設計の原則、画面の一覧と遷移、画面ごとの項目と操作。どの入口も /api/v1 だけを通る。
numbered: true
meta:
  - [状態, '<span class="badge ok">今</span> 設定と鍵の API（#174）、CLI と MCP（#171）は済。画面の作り直しは #173 で作っている']
  - [関係する文書, '[API の設計](api.md)・[基本設計書：画面](basic-design.md#observability)・[使い方](manual.md)・[ADR 0101](https://github.com/hrt-0522/buildia/blob/main/docs/adr/0101-screen-design-principles.md)']
---

{#about}
## この文書について

標準の 12 種類の設計書のうち「画面設計書」にあたる（[基本設計書 5.3](basic-design.md#graph)、スキル `screens`）。画面だけでなく、CLI のコマンドと MCP の道具も、人やエージェントが触る入口なので、ここに書く。

入口は、どれも API（`/api/v1`）の薄い客。画面の中に判断や計算を置かない。画面でしかできない操作を作らない（[API の設計](api.md)、[ADR 0103](https://github.com/hrt-0522/buildia/blob/main/docs/adr/0103-settings-and-keys-through-the-api.md)）。入口が使う客は OpenAPI から作る（[ADR 0100](https://github.com/hrt-0522/buildia/blob/main/docs/adr/0100-thin-clients-from-openapi.md)）。

{#principles}
## 設計の原則

画面の作りは、世の中で確かめられた原則にそろえる（[ADR 0101](https://github.com/hrt-0522/buildia/blob/main/docs/adr/0101-screen-design-principles.md)）。どの画面も、下の表で確かめる。

### 使いやすさの 10 の原則（Nielsen）

{.label-first}
| 原則 | この画面での形 |
|---|---|
| 状態が見える | 読み込み中は形だけの骨組み。サーバーとのつながり（知らせの流れ）と fleet が生きているかを、左のペインの下に出す。操作の結果は知らせ（トースト）で出す |
| 実際の言葉に合わせる | 画面の言葉は「答える問い」（今だれが何を待っているか、など）と、Buildia の言葉（タスク・関門・改善項目）。HTTP の状態の数は人に見せない |
| 人が主導権を持つ | 引き出しと対話は Esc で閉じる。止めるスイッチは、もう一度押せば戻る。本番の設定は 1 つ前に戻せる |
| 一貫している | ボタン・表・バッジ・空のとき・失敗のときを部品にし、全部の画面で同じものを使う。色・余白・文字の大きさはトークンだけ |
| 誤りを防ぐ | 元に戻しにくい操作（案の採用・見送り、巻き戻し、鍵の取り消し、止める）は、確かめの対話を通らないと送らない。入力は送る前に形を確かめる（名前の形、1 日の上限の範囲） |
| 覚えなくてよい | 今いる場所のパンくず。アプリは左上から切り替える。コマンドパレット（⌘K）で画面とアプリに飛べる |
| 柔軟で効率がよい | キーボードの近道（⌘K、`[` で左のペインをたたむ）。表は並べ替えと絞り込みができる。左のペインの幅を変えられる |
| 美しく、最小限 | 1 つの画面は 1 つの問いに答える。数字は表と小さなグラフ。飾りの色は使わず、色は状態だけに使う |
| 誤りから戻れる | 失敗は、理由（Problem Details の `detail`）と「やり直す」ボタン。ログインが要るときは、ログインの案内 |
| 助けと説明 | 画面の題の下に、その画面が答える問いを 1 行で書く。空のときは、何をすると埋まるかを書く |

### 配置（逆 L 字）

```text
┌──────────────┬─────────────────────────────────────────────┐
│ アプリの切替 ▾ │ パンくず：アプリ › 試しのアプリ › タスクの図      [操作] │
│ 移動… ⌘K      ├─────────────────────────────────────────────┤
│              │                                             │
│ 概要          │ [● ランナーの状態 …        自動の仕事を止める] │
│ つくる        │                                             │
│  要求定義 …    │              本文（画面ごとに幅を選ぶ）           │
│ 確かめる       │                                             │
│  確認待ち  (3) │                                             │
│  失敗     (2) │                                             │
│ 良くする・設定  │                                             │
│ …            │                                             │
│ ──────────── │                                             │
│ ● fleet  ◐ 色 │                                             │
│ 画面の鍵 ログアウト│                                             │
└──────────────┴─────────────────────────────────────────────┘
               ↑ 区切り（ドラッグで幅を変える。Enter でたたむ）
```

- **左のペイン**：既定 240px。ドラッグで 200〜400px に変えられる。たたむと 56px のアイコンの列になる。幅とたたんだ状態はブラウザ（`localStorage` の `ac.sidebar`）に覚える
- **区切り**：WAI-ARIA の Window Splitter の形。`role="separator"`・`aria-orientation="vertical"`・`aria-valuenow`（幅）・`aria-valuemin`・`aria-valuemax`・`aria-controls`。←→ で 16px ずつ、Home で最小、End で最大、Enter でたたむ・戻す。ダブルクリックで既定の幅に戻す
- **狭い画面**（768px 未満）：左のペインは引き出しになる。上のメニューのボタンで開き、Esc か外を押すと閉じる。開いている間は、フォーカスを引き出しの中に閉じ込める
- **本文の幅**：図と表の画面（タスクの図・トレース・品質と費用・評価・実行の一覧）は広く（ペインの残り全部）、読み物と入力の画面（要求定義・設定・ログイン）は狭く（最大 768px）

### 見た目の決まり（トークン）

`ui/src/index.css` に 1 か所で決める。画面は、ここにある名前だけを使う（`bg-surface`、`text-muted` など）。

{.label-first}
| 種類 | 名前 | 中身 |
|---|---|---|
| 色（面） | `canvas`・`surface`・`surface-2`・`border` | 背景・カード・一段沈んだ面・線。OKLCH で、明るい・暗いの 2 組 |
| 色（文字） | `fg`・`muted`・`subtle` | 本文・補い・薄い補い。背景に対して 4.5:1 以上 |
| 色（意味） | `accent`・`good`・`bad`・`wait`・`busy` と、それぞれの `-soft` | 主な操作・合格・失敗・待ち・動いている。状態は色だけで伝えず、必ず文字かアイコンも出す |
| 文字 | 12・13・14・16・20・24px | 表と本文は 13〜14px（毎日見る道具の密度）。題は 20〜24px |
| 余白 | 4px の倍数 | 部品の中は 8・12px、部品の間は 16・24px |
| 角丸・影 | `rounded-md`（6px）・`shadow-sm`・`shadow-lg` | カードは線だけ。浮くもの（対話・メニュー・知らせ）だけに影 |

- 明るい・暗いは、既定で OS の設定（`prefers-color-scheme`）に合わせる。左のペインの下で「OS に合わせる・明るい・暗い」を選べ、ブラウザに覚える
- 動き（開く・閉じる）は 150ms 以内。OS で「動きを減らす」にしていれば動かさない

{#favicon}
### ファビコン

ブラウザのタブで画面を見分けるしるし（#184、[ADR 0105](adr/0105-favicon.md)）。「A」の 2 本の脚と、横棒の代わりの積み木。地の色は `accent`。

- 正本は `ui/public/favicon.svg`。明るい・暗いを SVG の中の `prefers-color-scheme` で切り替える（暗いときは地を明るい青、しるしを濃い色にする）
- `favicon.ico`（16・32・48）と `apple-touch-icon.png`（180、角は端末が丸める）は、SVG から `uv run python tools/build_favicon.py` で作る。色は明るい方だけ
- サーバーは `/favicon.svg`・`/favicon.ico`・`/apple-touch-icon.png` を鍵なしで返す（ログインの画面でも要る）。ほかの道は今までどおり画面

### 部品

`ui/src/components/` に置く。画面は部品を組み合わせるだけにする。

{.label-first}
| 部品 | 使うところ | 決まり |
|---|---|---|
| `Button` | すべての操作 | 主（1 画面に 1 つまで）・副・危ない・文字だけ。送っている間は押せなくし、回る印を出す |
| `DataTable` | 一覧 | 列の見出しを押すと並べ替え（`aria-sort`）。上に絞り込みの欄。行が無いときは「空のとき」を出す |
| `Card` | まとまり | 題・中身・下の操作 |
| `Badge` | 状態 | 色とアイコンと文字の 3 つで出す |
| `ConfirmDialog` | 元に戻しにくい操作 | 何が起きるかを 1 文で書き、押すボタンの名前を操作の名前にする（「採用する」）。危ない操作は、既定のフォーカスを「やめる」に置く |
| `Toast` | 操作の結果 | 右下に 5 秒。`aria-live="polite"`。失敗は消えずに残り、閉じるボタンを持つ |
| `Skeleton` | 読み込み中 | 最初の読み込みだけ。読み直しの間は前の中身を見せたまま |
| `ErrorState` | 読めなかった | 理由（`detail`）と「やり直す」。401 ならログインの案内 |
| `EmptyState` | 空のとき | 何をすると埋まるかを 1 文で |
| `CommandPalette` | ⌘K / Ctrl+K | 画面とアプリを、打った文字で絞って選ぶ。↑↓ と Enter。`role="combobox"` と `role="listbox"` |

{#screens}
## 画面の一覧

### 画面（ブラウザ）

URL はブックマークできる。アプリの外の画面は `/…`、アプリの中の画面は `/p/<名前>/…`。

{.label-first}
| まとまり | 画面 | URL | 答える問い | 使う API の操作 |
|---|---|---|---|---|
| ― | アプリの一覧 | `/` | どのアプリがあり、どれが待っているか | `list_products`・`get_fleet`・`create_product`・`adopt_product`・`pause_product`・`resume_product` |
| ― | 鍵 | `/keys` | どの入口に、どの鍵を出しているか | `list_keys`・`create_key`・`revoke_key` |
| ― | ログイン | `/login#<鍵>` | ― | `create_session` |
| ― | 概要 | `/p/<名前>/` | 今どうなっていて、私の番はあるか（ループのどこまで進んだか、動いている枠とタスク） | `get_overview`・`get_product`・`list_interviews`・`list_features`・`list_waiting`・`list_improvements`・`list_failures`・`stream_events` |
| つくる | 要求定義 | `…/interviews`・`…/interviews/<ID>` | 何を作るかの対話 | `list_interviews`・`get_interview`・`create_interview`・`post_interview_message`・`start_interview` |
| つくる | 機能 | `…/features` | 機能がどのフェーズまで進んだか | `list_features` |
| つくる | タスクの図 | `…/tasks` | タスクがどうつながり、どこで止まっているか | `list_tasks`・`get_product` |
| つくる | 実行の一覧・実行 | `…/runs`・`…/runs/<ID>` | 実行 1 つで何が起きたか | `list_runs`・`get_run` |
| 確かめる | 確認待ち | `…/waiting` | 人が何を見ればよいか | `list_waiting` |
| 確かめる | 失敗 | `…/failures` | 何が落ち、どう直したか | `list_failures` |
| 確かめる | トレース | `…/traces` | このタスクはなぜ落ちたか、どこで時間を使ったか | `list_traces` |
| 確かめる | ランナーのログ | `…/log` | ランナーが何を書いたか | `read_runner_log` |
| 良くする | 改善項目 | `…/improvements` | 入口の Issue と PR をどう仕分けたか | `list_improvements`・`get_product` |
| 良くする | 品質と費用 | `…/quality` | 良くなっているか | `get_quality` |
| 良くする | 役ごとの数 | `…/metrics` | どの役がトークンと時間を使ったか | `list_role_metrics`・`list_task_metrics` |
| 良くする | 評価 | `…/evaluation` | どの設定が良いか、採点役は信じられるか | `get_evaluation`・`list_experiments`・`rate_experiment_run` |
| 良くする | 設定の直しの案 | `…/proposals` | 案を採用するか | `list_proposals`・`get_production_config`・`adopt_proposal`・`reject_proposal`・`rollback_production_config` |
| 設定 | アプリの設定 | `…/settings` | このアプリの自動の仕事をどこまで許すか | `get_product_settings`・`update_product_settings`・`pause_product`・`resume_product` |

### CLI（`buildia`）

OpenAPI の操作 1 つがコマンド 1 つ（[ADR 0102](https://github.com/hrt-0522/buildia/blob/main/docs/adr/0102-cli-and-mcp-from-operations.md)）。名前は operation_id の `_` を `-` にしたもの。

{.label-first}
| 例 | すること |
|---|---|
| `buildia list-products --all` | アプリの一覧（全部のページ） |
| `buildia create-product --name my-app --title "わたしのアプリ"` | 新しいアプリを作る依頼を置く |
| `buildia pause-product my-app`・`resume-product my-app` | 止める・動かす |
| `buildia update-product-settings my-app --daily-limit 3 --dependabot false` | 設定を変える |
| `buildia create-interview my-app --body @要求.json` | 要求定義の対話を始める（送る中身をファイルから） |
| `buildia list-experiments` | 評価の実験の一覧 |
| `buildia stream-events my-app` | 変わったことの知らせを流し続ける |
| `buildia --help`・`<コマンド> --help` | コマンドの一覧と、引数（OpenAPI の説明から作る） |

### MCP（`python -m buildia.client.mcp`）

道具は OpenAPI の操作 1 つに 1 つ。範囲が read と operate のものだけ出す。admin（本番の設定・鍵）と、知らせの流れ・session は出さない。

{.label-first}
| 例 | 注記 |
|---|---|
| `list_products`・`get_overview`・`list_waiting`・`list_failures`・`get_quality` | 読むだけ（`readOnlyHint`） |
| `create_product`・`create_interview`・`post_interview_message`・`start_interview`・`update_product_settings` | 書き換える |
| `pause_product` | 書き換える。自動の仕事が止まる（`destructiveHint`） |

{#flow}
## 画面の遷移

```text
/login#<鍵> ──ログイン──▶ /（アプリの一覧）◀──────────── どの画面からも：左上のアプリの切替・パンくず・⌘K
                          │  ├─ 新しいアプリ（名前と題）──▶ 作っている途中に並ぶ ──▶ /p/<名前>/interviews
                          │  ├─ 取り込む（owner/名前）────▶ 作っている途中に並ぶ
                          │  └─ 鍵 ─────────────────────▶ /keys（作る → 鍵を一度だけ見せる）
                          ▼
                    /p/<名前>/（概要：あなたの番・ループの図・枠・タスク）
                          ├─ 確認待ち ─▶ 実行 /runs/<ID>
                          ├─ タスクの図 ─▶ PR（GitHub）・トレース
                          ├─ 要求定義 ─▶ 対話 /interviews/<ID> ─「この要求書で始める」─▶ 機能
                          ├─ 失敗 ─▶ 実行
                          ├─ トレース ─▶ 実行・機能のトレース
                          ├─ 品質と費用・役ごとの数・評価
                          ├─ 設定の直しの案 ─「採用する」─▶ 確かめの対話 ─▶ 本番の設定が変わる
                          └─ 設定 ─「保存する」─▶ 知らせ
```

- ログインが要る答え（401）が来たら、どの画面でもログインの案内を出す
- 知らせの流れ（`…/events`）が届くと、開いている画面が読み直す。流れが切れている間は、左のペインの下に「つながっていません」と出す

{#items}
## 画面ごとの項目と操作

どの画面も、上に題と「答える問い」の 1 行を出し、読み込み中は骨組み、読めなければ理由とやり直すボタン、空なら空のときの説明を出す。

### アプリの一覧（`/`）

- 表：題（と名前）・状態（動いている・止めている・作っている途中）・タスクの数・確認待ち・リポジトリ。行を押すと、そのアプリへ
- 「新しいアプリ」：名前（小文字・数字・ハイフン、2〜40 文字。送る前に形を確かめる）と題。送ると「作っている途中」に並ぶ
- 「取り込む」：`owner/名前` と題
- 止める・動かす：行の右のボタン。止めるときは確かめの対話（「自動の仕事が止まります」）
- fleet が生きていなければ、上に知らせの帯

### 鍵（`/keys`、admin）

- 表：名前・入口（画面・CLI・MCP）・範囲・作った時刻・最後に使った時刻・状態。取り消したものは薄く出す
- 「鍵を作る」：名前・入口・範囲（入口を選ぶと、既定の範囲を入れる：画面は read・operate・admin、CLI は read・operate、MCP は read・operate）。作ると、鍵そのものを一度だけ出し、写すボタンと、使い方（CLI の環境変数、Claude Code の `claude mcp add` の行）を添える
- 取り消す：確かめの対話（「この鍵を使っている入口は、すぐに入れなくなります」）。今使っている鍵は取り消せない（ボタンを出さない）

### 上の状態の帯（アプリの中のどの画面にも）

- パンくずの下、題の上に 1 行の帯を置く（[ADR 0108](adr/0108-hub-and-status-bar-from-evertome.md)）。ランナーが動いているか・止めているか・利用枠の上限で待っているか・どの実行が動いているかを、点と文字で出す
- 右に主な操作を 1 つ：「自動の仕事を止める」（確かめの対話を通す）か「自動の仕事を動かす」。設定の画面の止めるスイッチと同じ操作

### 概要（`…/`）

アプリのハブ。上から順に次を並べる。

- **あなたの番**（あるときだけ）：人の確認待ちのタスクと、聞き手が返事を待つ対話。黄の枠で目立たせ、1 行ずつ押すとその画面へ
- **Buildia のループ**：要求定義 → 設計と計画 → 実装 → マージ → 改善 の 5 つの段のカード。段ごとに、状態（まだ・進んでいる・あなたの番・済み）、数の要約、その段で働く役と関門、詳しい画面へのリンク。改善の段は点線の枠で、実装の段へ戻ることを書く
- **枠**（同時に動かす数）とタスクの表（状態・ノード・依存先）

画面は API の答えを数えて並べるだけで、判断はしない（数え方は `ui/src/lib/loop.ts`）。

### 実行（`…/runs/<ID>`）

- 詳細の型：見出し（実行の名前・役・タスク・ノード・時刻）、要約の欄（結果・時間・出力トークン・額・メモリの最大。タブを替えても残る）、タブ（まとめ・エージェントのやり取り・コンテナのログ）
- タブは同じ実行の別の見方だけに使う。ほかの画面への案内はリンクにする（「トレースで時間の使い方を見る」）

### 確認待ち・失敗・改善項目

- 表（並べ替え・絞り込み）。行から、実行・タスク・PR に飛べる

### タスクの図（`…/tasks`）

- 依存関係の図（広い本文）。タスクの状態は色とアイコンと文字。押すと、そのタスクのブランチ・PR・CI・試行の数を右に出す

### トレース（`…/traces`）

- 仕事の単位ごとの時間軸。スパンを押すと、属性と、関門の判定を出す

### 要求定義（`…/interviews`・`…/interviews/<ID>`）

- 一覧と「新しい対話」
- 対話：左に会話、右に要求書の下書き（狭い画面では上下）。聞き手の質問には選択肢のボタンで答える。「この要求書で始める」は確かめの対話を通す

### 品質と費用・役ごとの数・評価

- 数字はカード、移り変わりは小さなグラフ、細かいものは表

### 設定の直しの案（`…/proposals`、admin）

- 案の一覧（状態・根拠の点の差・基準が古いか）。案を開くと根拠の表
- 「採用する」「見送る」「1 つ前に戻す」は、確かめの対話を通す（何が変わるかを書く）。作り物の実験の案は、さらに「作り物の実験の案です」と書いて確かめる

### アプリの設定（`…/settings`）

- 題（1〜80 文字）
- Dependabot の PR を扱うか（切り替え）
- 1 日の上限（0〜100。0 なら自動で始めない）
- 止めるスイッチ（今の状態と理由）
- 「保存する」は変えた項目だけを送る（`PATCH`）。保存したら知らせ。ランナーは、次に入口を見るときに読み直す

{#entries}
## 入口ごと

{.label-first}
| | 画面 | CLI | MCP |
|---|---|---|---|
| 使う人 | 本人（ブラウザ） | 本人・スクリプト | Claude Code などのエージェント |
| できる操作 | 全部 | 全部（session を除く） | read・operate の範囲（admin・知らせの流れ・session を除く） |
| 作り | `ui/`（React・TypeScript・Vite・Tailwind） | `buildia.client.cli` | `buildia.client.mcp`（stdio） |
| 客 | `ui/src/lib/api.ts`（型は `schema.ts`） | `buildia.client` | `buildia.client` |
| 鍵 | ログインでクッキー | `BUILDIA_KEY` かキーチェーン | MCP の設定の `BUILDIA_KEY` |
| 変化の受け取り | `…/events` | `stream-events` | 読み直す（道具を呼ぶ） |
| テスト | 本物のブラウザ（`tests/server/test_screens.py`）と axe | 作り物の置き場所のサーバーに本当に呼ぶ | 同じ。MCP の客から道具の一覧と呼び出し |

{#changes}
## 変更の記録

{.label-first}
| 日付 | 変えたこと |
|---|---|
| 2026-12-12 | ファビコンを足した（#184） |
| 2026-12-12 | 書き始めた。設計の原則・配置・トークン・部品・画面の一覧（設定と鍵を足した）・CLI と MCP（#171・#173・#174） |
