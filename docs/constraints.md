---
title: 制約
kicker: APPLICATION CREATOR · 制約
lead: Application Creator を作るときに選べないこと。規約とお金・動く環境・外のサービス・人と決まり。
numbered: true
meta:
  - [関係する文書, '[要件定義書](requirements.md)・[利用者と関係者](stakeholders.md)・[セキュリティ](security.md)']
---

{#about}
## この文書について

Application Creator を作るときに選べないことを 1 枚にまとめる（arc42 の 2 節）。今を表す文書なので、制約が変わったら一緒に直す。

制約は、設計で選んだこととは違う。「ほかの案を選べない、選ぶと大きな代わりを払う」ものだけを書く。設計で選んだことは [基本設計書](basic-design.md) にある。番号は消さない。やめた制約は「やめた」と書いて残す。

{#rules-money}
## 規約とお金

{.label-first}
| 番号 | 制約 | 守り方 | 出典 |
|---|---|---|---|
| C-01 | Claude は本人のサブスクリプション（プラン）の利用枠で使う | コンテナに渡すのは `claude setup-token` で作った長期トークン（`CLAUDE_CODE_OAUTH_TOKEN`）だけ | [実行環境](requirements.md#runtime)・[9.2](basic-design.md#sandbox) |
| C-02 | Anthropic の方針（プランで Agent SDK を使えるか）は、今年何度も変わった | 認証は設定 1 か所で「プランのトークン」と「API キー」を切り替えられる | [9.3](basic-design.md#sandbox)・[この文書について（基本設計書）](basic-design.md#about) |
| C-03 | 他人のサブスクリプションのログインを預からない。だから道具は配らない | トークンは本人の Mac のキーチェーンにだけ置く | [利用者と関係者](stakeholders.md#scale) |
| C-04 | 利用枠には上限がある。かかる時間は利用枠で決まるので、約束しない | 上限の返事を受けたら、全体で新しい実行を止め、戻る時刻まで待つ。モデルを下げない | [オーケストレーション](requirements.md#orchestration)・[8.3](basic-design.md#orchestration) |
| C-05 | 品質を時間とお金より先にする | モデルは役の設定に版を固定した名前で書き、自動で下げない | [品質の要件](quality.md#priority) |
| C-06 | GitHub は Free のプライベートリポジトリ。ブランチの保護（CI の合格を必須にする設定）が使えない | ランナーがマージの関門になる。CI が全部通ったコミットを指定してマージする | [10.2](basic-design.md#github) |

{#environment}
## 動く環境

{.label-first}
| 番号 | 制約 | 今の形 | 出典 |
|---|---|---|---|
| C-10 | 本人の Mac 1 台（MacBook Air M3、メモリ 8GB）で動かす | サーバーと受け口の見張りは launchd で常駐。fleet はサーバーが起こす | [実行環境](requirements.md#runtime)・[運用の手順：配置](operations.md#deployment) |
| C-11 | 同時に動かすエージェントは、全体で 2 つまで（プロダクトの数によらない） | Colima の VM は CPU 4・メモリ 4GB から。コンテナごとのメモリの上限 1.5GB。VM の空きが 2GB を切ったら待つ | [8.2](basic-design.md#orchestration) |
| C-12 | コンテナは Colima（Linux）で動かす。Colima がコンテナに見せるのは、ホームの下だけ | 置き場所は `~/Private/Tech/Dev/application-creator-home`。マウントするものを `/var/folders/…` に置かない | [サンドボックス](requirements.md#sandbox)・[運用の手順：配置](operations.md#deployment) |
| C-13 | 蓋を閉じた Mac は止まる | 蓋が開いている間は caffeinate で眠らせない。開いたら続きから動く | [実行環境](requirements.md#runtime) |
| C-14 | ディスクに限りがある（2026-11-26 に満杯になった） | Mac と VM の空きが 4GB を切ったら、新しいコンテナを起こさずに待つ | [11.5](basic-design.md#improvement)・[障害の振り返り](postmortems.md) |
| C-15 | エージェントのコンテナに、GitHub の書き込み権限と本物の AWS の認証情報を渡さない | push・PR・マージはランナーだけ。コンテナを起こすとき AWS の環境変数を消す | [サンドボックス](requirements.md#sandbox)・[セキュリティ](security.md) |
| C-16 | 秘密（GitHub の PAT・Claude のトークン）は、Mac のキーチェーンか環境変数に置く。チャットや設定ファイルに書かない | fleet がキーチェーンから取り出す | [実行環境](requirements.md#runtime) |
| C-17 | Python 3.12 以上と uv。エージェントは Claude Agent SDK（Python） | `pyproject.toml` の `requires-python` | [技術の選定](basic-design.md#stack) |
| C-18 | 画面は Mac で Node なしで動かす | `ui/` を書き出した `server/static/` を git に入れる。CI が食い違いを検査する | [CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md) |
| C-19 | Mac で動かすもの（Colima・キーチェーン・本物の役）は、クラウドの Claude から直接動かせない | Mac の受け口（`runs/jobs/`）に依頼のファイルを置く | [運用の手順：決まり](operations.md#rules) |

{#services}
## 外のサービス

{.label-first}
| 番号 | サービス | 何に使うか | 縛られること | 出典 |
|---|---|---|---|---|
| C-20 | Anthropic（Claude） | すべてのエージェント | 規約と利用枠。モデルの名前と SDK の変更に合わせる | [技術の選定](basic-design.md#stack) |
| C-21 | GitHub | プロダクトのリポジトリ・Issue・PR・Actions・Dependabot。Application Creator 自身の開発 | fine-grained PAT で、新しいリポジトリを作るので対象は「All repositories」。ブランチの保護が使えない（C-06） | [10.1](basic-design.md#github) |
| C-22 | AWS Emulator | E2E で AWS の代わり | 未実装の操作は 501。IAM とリソースポリシーは評価しないので、セキュリティのテストに使えない | [サンドボックス](requirements.md#sandbox)・[9.4](basic-design.md#sandbox) |
| C-23 | パッケージの置き場（PyPI・npm・Docker Hub など） | イメージと依存 | 直した版がまだ出ていない脆弱性は、上流を待つ（#48） | [基本設計書：CI](basic-design.md#ci) |

{#people}
## 人と決まり

{.label-first}
| 番号 | 制約 | 出典 |
|---|---|---|
| C-30 | 作るのも使うのも本人 1 人。人が判断するのは決めた場面だけで、ループは止めない | [人の関わり方](requirements.md#human) |
| C-31 | 1 エージェント = 1 タスク。合否はエージェントに判断させず、CI とプログラムが決める | [エージェントの原則](requirements.md#principles) |
| C-32 | 新機能を決めること・デプロイ・リリースブランチへのコピーは人がする。Application Creator はしない | [範囲](requirements.md#scope) |
| C-33 | main への変更は、すべて Issue → ブランチ → PR → CI → squash マージ。テストを先に書く | [Git と GitHub](requirements.md#git)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md) |
| C-34 | 文書は日本語。平易な言葉で、1 文を短く。人と AI が読む文書は md が正本で、HTML はコードで作る | [受け渡すものの形](requirements.md#phases)・[文書の一覧](documents.md) |
| C-35 | 人にコマンドを打ってもらわない。頼むのは受け口の見張りの最初の設置と、見張りが止まったときだけ | [運用の手順：決まり](operations.md#rules) |
| C-36 | 手持ちのリポジトリでは、ラベル `application-creator` を付けた Issue だけを扱う | [D9](basic-design.md#decisions) |

{#open}
## 決めていないこと

{.label-first}
| こと | 推奨 |
|---|---|
| Mac の外（クラウド）で動かすか | 今は決めていない。動かすなら、秘密の置き場・外からの入口・鍵を出す役（[API の設計](api.md#future)）を先に決める |
| 利用枠を API キーに切り替えるか | 方針が変わったときだけ。切り替えは C-02 の設定 1 か所で済む |
