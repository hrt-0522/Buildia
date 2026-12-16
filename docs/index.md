---
title: Buildia
kicker: BUILDIA
lead: 人が決めた新機能を、要求定義から main へのマージまで、AI エージェントの自律的なループで実装し続けるオーケストレーションシステム。運用で見つかった問題も、エージェントが自分で起票して直し続ける。
numbered: false
---

{#principles}
## 大事にすること

- **1 エージェント = 1 タスク**（絶対に守る）
- フェーズの間は、確定した設計物（ファイル）だけを手渡す
- 合否はエージェントに判断させない。CI が機械的に決める
- 推論が要る処理だけをエージェントに、決まった手順はプログラムに
- 作る過程（ログ・トレース・メトリクス）を、すべて見えるようにする

{#documents}
## 文書

{.label-first}
| 文書 | 状態 | 中身 |
|---|---|---|
| [プロダクトロードマップ（2026-12-17）](roadmap-2026-12-17.md) | 方針決定 | 待ち時間に共通ポータルで頼み、使い始めるまでをどう試すか |
| [要件定義書](requirements.md) | <span class="badge ok">確定 v1.9</span> | 何をするか。範囲、フェーズ、人の関わり方、オーケストレーション、Git、継続的改善、実行環境、サンドボックス、CI、可視化、機能の要件の番号 |
| [基本設計書](basic-design.md) | <span class="badge ok">確定 v1.9</span> | どう作るか。全体の構成、技術、データ、フェーズのグラフ、役、品質ゲート、サンドボックス、GitHub、可視化 |
| [文書の一覧](documents.md) | <span class="badge draft">そろえている途中</span> | 32 本の標準の文書の表。どの文書が「ある・まだ・要らない」か |
| [利用者と関係者](stakeholders.md) | <span class="badge ok">今</span> | 誰が、どんな場面で使い、何を期待するか。関係する外のサービス |
| [制約](constraints.md) | <span class="badge ok">今</span> | 選べないこと。規約とお金・動く環境・外のサービス・人と決まり |
| [横断の考え方](crosscutting.md) | <span class="badge ok">今</span> | 秘密・閉じ込め・合否の決め方・誤りの扱い・止めない・記録・設定のバージョン |
| [セキュリティ](security.md) | <span class="badge ok">今</span> | 脅威モデル。守るもの・入口・脅威（STRIDE）・手当て・残るリスク |
| [API の設計](api.md) | <span class="badge ok">今</span> | /api/v1 の決まり。道の形・型・失敗の形・一覧・入口ごとの鍵・操作の記録・テスト |
| [観測の設計](observability.md) | <span class="badge draft">M12 で作っている</span> | 記録の出し方と置き場。OpenTelemetry・約束 1〜3・トレースの単位 |
| [評価の設計](evaluation.md) | <span class="badge draft">M15 で作っている</span> | 外からの採点。問題のセット・隠した受け入れテスト・設定の比べ方・LLM と人の採点 |
| [品質の要件](quality.md) | <span class="badge ok">今</span> | ISO/IEC 25010 の 9 つの品質特性ごとの目標と、品質シナリオ |
| [監視の目標（SLO）](slo.md) | <span class="badge draft">M12 で作っている</span> | 5 つの SLO と、誤差の予算の減り方で知らせる決まり |
| [テストの方針](testing.md) | <span class="badge ok">今</span> | テストを先に書く決まり、テストの種類、CI で回すもの |
| [運用の手順](operations.md) | <span class="badge ok">今</span> | 配置、常駐の設置・更新・止め方、止まったときにすること、リリースとバージョン |
| [障害の振り返り](postmortems.md) | <span class="badge ok">記録</span> | 起きたこと・原因・直したこと（2026-11-26 の見張りの止まり） |
| [使い方](manual.md) | <span class="badge ok">今</span> | 使う人の手引き。画面の開き方、アプリの作り方、要求定義の対話、止め方 |
| [依存とライセンス](dependencies.md) | <span class="badge ok">今</span> | 使っている部品の版・使い道・ライセンス。版の固定と脆弱性の検査 |
| [用語集](glossary.md) | <span class="badge ok">今</span> | Buildia の言葉 |

{#flow}
## 流れ

<!-- flow: 要求定義(人) | 要件定義 | 基本設計 | 詳細設計 | 実装 | テスト | 運用 -->

人が関わるのは、要求定義の対話（点線）と、止まったタスクの確認だけ。詳細設計から main へのマージまでは、タスクごとに並べて（同時に最大 2）回る。

{#next}
## 次にやること

M0（土台）から作り始める。実装の順番（M0〜M7）・進み具合・スパイクの結果は、AI 向けの md として `notes/` にある。

このサイトは `docs/*.md`（正本）から `tools/build_docs.py` で作っている。直すときは md を直して作り直す。
