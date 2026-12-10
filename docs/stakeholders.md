---
title: 利用者と関係者
kicker: APPLICATION CREATOR · 利用者と関係者
lead: Application Creator を誰が、どんな場面で使い、何を期待するか。関係する外のサービスと、守ることも書く。
numbered: true
meta:
  - [関係する文書, '[要件定義書](requirements.md)・[制約](constraints.md)・[セキュリティ](security.md)・[API の設計](api.md)']
---

{#about}
## この文書について

Application Creator を使う人と、関わる人・もの・サービスを表す。今を表す文書なので、利用者や関係者が変わったら一緒に直す。できることの全部は [要件定義書の機能の要件](requirements.md#fr)、選べないことは [制約](constraints.md) にある。お手本は Textbook Creator の利用者と関係者（docs/product/stakeholders.md）。

{#list}
## 一覧

{.label-first}
| 人・もの | 種類 | 今いるか | 何をするか | 何を期待するか |
|---|---|---|---|---|
| 本人（持ち主） | 利用者 | いる | 新しいプロダクトを作るか、手持ちのリポジトリを取り込む。新機能を決め、要求定義の対話で持ち込む。直してほしいことを Issue にしてラベルを付ける。止まったタスクを確かめる | 見ていないあいだも、機能が CI を通って main に入り続ける。人が判断するのは、決めた場面だけ（[人の関わり方](requirements.md#human)） |
| 本人（運用する人） | 利用者 | いる | 常駐を置き直し、main の最新にする。Mac の受け口に依頼のファイルを置いて頼む | ターミナルにコマンドを打たされない。止まったら知らせが来る（[運用の手順](operations.md)） |
| 本人（開発する人） | 利用者 | いる | Application Creator 自身の Issue を書き、コードと文書を直す（Claude Code と一緒に） | 文書が標準の型でそろい、抜けを CI が止める（[文書の一覧](documents.md)） |
| エージェント（役） | 関係するエージェント | いる | 聞き手・要件定義役・基本設計役・テスト作成役・実装役・起票役など。1 つの役が 1 つのタスクだけを、1 つのコンテナでする（[役](basic-design.md#roles)） | 渡された設計物だけで仕事ができる。書いてよい場所がはっきりしている |
| オーケストレーター | 関係するエージェント | いる | 実行の計画（順番・積み方・同時に動かす組）を構造化した出力で返す | 計画をランナーが検査してから使う。合否は決めない |
| ランナーとサーバー（プログラム） | 中の部品 | いる | 決まった手順を全部する。コンテナの起動と破棄、push・PR・マージ、合否の判定 | ― |
| Textbook Creator | 関係するプロダクト | まだ | 本人のもう 1 つの道具。Application Creator を「Issue から自分を直すエージェント」として関係者に挙げている | 取り込んだリポジトリとして、`application-creator` のラベルの Issue を直してもらう（[取り込み](basic-design.md#improvement)） |
| プロダクトの利用者 | 間接の利用者 | プロダクトによる | Application Creator が作ったソフトウェアを使う | プロダクトが要求どおりに動く。デプロイは本人の側で、Application Creator の外 |
| GitHub | 外のサービス | いる | プロダクトのリポジトリ・Issue・PR・Actions（CI）・Dependabot。Application Creator 自身のリポジトリと CI | ― |
| Anthropic | 外の提供元 | いる | モデルと Claude Agent SDK・Claude Code、サブスクリプションの利用枠を出す。利用の規約を決める | 規約どおりに使う（[制約](constraints.md#rules-money)） |
| AWS Emulator | 外の道具 | いる | コンテナの中で AWS の API の代わりをする | 本物の AWS を使わずに E2E が動く |
| クラウドで運用する人 | 利用者 | まだ | Mac の外（クラウド）で Application Creator を動かす | 入口ごとの鍵と、人ごとの区別（[API の設計](api.md#future)） |

{#scenes}
## 場面

### 本人が新機能を持ち込む（今の主な場面）

- **どこで**：Mac のブラウザで常駐の画面（ふつうは `http://127.0.0.1:8765`）を開く
- **何を**：プロダクトを選び（無ければ作るか取り込む）、聞き手と要求定義の対話をして「この要求書で始める」を押す。あとは要件定義から main へのマージまで、エージェントとプログラムが進める
- **見るもの**：いま動いているもの・タスクの図・トレース・メトリクス・失敗・確認待ち（[画面](basic-design.md#observability)）
- **期待**：利用枠が尽きても待って続きから動く。人の確認が要るのは、上限を超えたタスクと同じ失敗で止まった項目だけ

### 本人が Issue で直してほしいことを伝える

- **どこで**：プロダクトのリポジトリの GitHub の Issue
- **何を**：Issue を立て、ラベル `application-creator` を付ける。ラベルの無い Issue は見ない（[D9](basic-design.md#decisions)）
- **期待**：15 分以内に仕分けられ（[SLO `intake`](slo.md#slos)）、直しなら改善項目に、機能の追加なら要件定義から流れる

### 本人が Application Creator を運用する

- **どこで**：接続済みのフォルダの `runs/jobs/`（Mac の受け口）
- **何を**：`update` と `try_service.py` の依頼を置き、結果の `runs/<ID>.log` を読む
- **期待**：人がコマンドを打つのは、受け口の見張りの最初の設置と、見張りが止まったときだけ

### スクリプトやエージェントが操作する（M13 で作っている）

- **どこで**：CLI と、これからの MCP。どれも同じ `/api/v1` を通る（[API の設計](api.md)）
- **何を**：画面でできる操作を、鍵の範囲（read・operate・admin）の中で行う
- **期待**：画面と同じ型と失敗の形。どの鍵が何をしたかが記録に残る

{#protect}
## 関係者ごとに守ること

{.label-first}
| 関係者 | 守ること | どこで守るか |
|---|---|---|
| 本人 | 作るものの品質を下げない（モデルを下げない・テストを先に書く・CI が合否を決める） | [品質の要件](quality.md)・[品質ゲート](basic-design.md#gates) |
| 本人 | 自動の仕事が回り続けて、利用枠・ディスク・CI を使い切らない | [回り続けない仕組み](basic-design.md#improvement)（止めるスイッチ・1 日の上限・ディスクの待ち） |
| 本人 | 手持ちのリポジトリで、頼んでいない Issue に手を付けない。依存の更新を勝手に扱わない | ラベル `application-creator` だけを見る。取り込んだリポジトリでは Dependabot を既定で扱わない（[11.3](basic-design.md#improvement)） |
| GitHub | main に CI を通っていないものを入れない。main に直接 push しない | ランナーのマージの関門（[10.2](basic-design.md#github)）・SLO `merge_on_green` |
| Anthropic | 本人のサブスクリプションのトークンだけを使う。他人のログインを預からない | [制約](constraints.md#rules-money) |
| プロダクトの利用者 | 本番のデプロイは本人の側で決める | [範囲](requirements.md#scope)（デプロイは含まない） |

{#scale}
## 大きな規模で届かない点

今は 1 人が 1 台の Mac で使う形。利用者が増えたときに足りない点を挙げる。

{.label-first}
| 点 | 今 | 大きな規模で要るもの |
|---|---|---|
| 使う人の区別 | ない。鍵は入口ごとで、人ごとではない（[API の設計](api.md#keys)） | 人ごとのアカウントと、プロダクトごとの権限。鍵を出す役を OpenID Connect に替える |
| 利用枠 | 本人のサブスクリプションを、全部のプロダクトで共有する | 利用者ごとの API キーと上限（[制約](constraints.md#rules-money)） |
| 動かす場所 | 本人の Mac 1 台。同時に 2 つまで | クラウドで動かす形。今は決めていない |

{#open}
## 決めていないこと

{.label-first}
| こと | 推奨 |
|---|---|
| Textbook Creator を取り込んで直すのをいつ始めるか | 取り込み（M9）の確かめが済んでいるので、Textbook Creator の側で `application-creator` のラベルを付けた Issue から始める。始める時期は本人が決める |
| 道具を人に配るか | 配らない。配るなら、各自の API キーと人ごとのアカウントを先に作る |
