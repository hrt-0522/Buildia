---
title: 設計判断の記録（ADR）
kicker: BUILDIA · 設計判断の記録
lead: なぜそう決めたかの記録。1 枚に 1 つの判断を書く。書いたら消さず、変えるときは新しい 1 枚を足す。
numbered: false
meta:
  - [関係する文書, '[基本設計書：決めたこと](../basic-design.md#decisions)・[文書の一覧](../documents.md)']
---

{#rules}
## 書き方

- 設計の判断をしたら、その判断を入れる PR で 1 枚足す（[ADR 0058](0058-adr-for-every-decision.md)）
- 置き場所は `docs/adr/NNNN-<短い英小文字の名前>.md`。番号は続き番号。0001〜0099 はこの一覧の続き、0100 から先は画面・CLI・MCP の作業が使う
- 前置きに `title`（`ADR NNNN：題`）・`status`・`date`（決めた日）を書く。`status` は proposed（案）・accepted（決めた）・superseded（置き換えた）のどれか。置き換えたら、古い方を superseded にして `superseded_by` に新しい番号を書く
- 見出しは 背景・決めたこと・選ばなかったもの・理由・影響 を、この順で 1 つずつ。プロダクトの ADR（`docs/design/adr/`、スキル `adr`）と同じ
- 書いたら消さない。中身が変わったら、新しい 1 枚を足す
- この一覧に 1 行足す。形と一覧の食い違いは `tests/test_adr.py` が確かめる
- 0001〜0011 は、基本設計書の「決めたこと」の D1〜D11 と同じ判断。0012〜0057 は、2026-12-12 に作業の記録・PR・文書からあとで書き起こした

{#list}
## 一覧

| 番号 | 題 | 状態 | 決めた日 |
|---|---|---|---|
| [0001](0001-no-human-in-requirements.md) | [要件定義に人は入らない](0001-no-human-in-requirements.md) | accepted | 2026-11-15 |
| [0002](0002-design-artifacts-in-product-repo.md) | [設計物をプロダクトのリポジトリにも入れる（Docs as Code）](0002-design-artifacts-in-product-repo.md) | accepted | 2026-11-15 |
| [0003](0003-github-issues-as-entry.md) | [運用の入口を GitHub Issues にそろえる](0003-github-issues-as-entry.md) | accepted | 2026-11-15 |
| [0004](0004-model-per-role.md) | [役ごとにモデルを割り当て、設定で入れ替えられるようにする](0004-model-per-role.md) | accepted | 2026-11-15 |
| [0005](0005-two-concurrent-agents.md) | [同時に動かすエージェントは全体で 2 つまで](0005-two-concurrent-agents.md) | accepted | 2026-11-15 |
| [0006](0006-squash-merge.md) | [マージは squash にする](0006-squash-merge.md) | accepted | 2026-11-15 |
| [0007](0007-one-fleet-for-all-products.md) | [1 つの常駐（fleet）が、登録したプロダクトをまとめて動かす](0007-one-fleet-for-all-products.md) | accepted | 2026-11-21 |
| [0008](0008-twelve-design-doc-kinds.md) | [プロダクトの設計書は全プロダクトで同じ 12 種類にし、1 種類に 1 スキル](0008-twelve-design-doc-kinds.md) | accepted | 2026-12-08 |
| [0009](0009-label-gated-issue-intake.md) | [手持ちのリポジトリでは、ラベル application-creator の Issue だけを拾う](0009-label-gated-issue-intake.md) | accepted | 2026-12-08 |
| [0010](0010-opentelemetry-otlp.md) | [観測の記録は、型で固めた約束と OpenTelemetry の OTLP で出す](0010-opentelemetry-otlp.md) | accepted | 2026-12-10 |
| [0011](0011-human-adopts-config-changes.md) | [評価の結果から本番の設定を変えるのは、人の採用だけ](0011-human-adopts-config-changes.md) | accepted | 2026-12-10 |
| [0012](0012-agent-decides-program-executes.md) | [判断はエージェント、決まった手順はプログラム（オーケストレーターはエージェント）](0012-agent-decides-program-executes.md) | accepted | 2026-11-15 |
| [0013](0013-one-agent-one-task-one-container.md) | [1 エージェント = 1 タスク = 1 コンテナ（Colima）](0013-one-agent-one-task-one-container.md) | accepted | 2026-11-15 |
| [0014](0014-programs-decide-pass-fail.md) | [合否は CI とプログラムが決める。エージェントに判断させない](0014-programs-decide-pass-fail.md) | accepted | 2026-11-15 |
| [0015](0015-three-layer-write-guard.md) | [書いてよい場所を OS・道具・差分の 3 重で守る](0015-three-layer-write-guard.md) | accepted | 2026-11-15 |
| [0016](0016-no-github-write-or-aws-creds-in-containers.md) | [エージェントのコンテナに GitHub の書き込み権限と本物の AWS の認証情報を渡さない](0016-no-github-write-or-aws-creds-in-containers.md) | accepted | 2026-11-15 |
| [0017](0017-aws-emulator-for-aws-tasks.md) | [AWS には公式の AWS Emulator を使い、AWS を使うタスクでだけ起動する](0017-aws-emulator-for-aws-tasks.md) | accepted | 2026-11-16 |
| [0018](0018-agent-sdk-on-plan-swappable-auth.md) | [Claude Agent SDK をプランの利用枠で動かし、認証を差し替えられるようにする](0018-agent-sdk-on-plan-swappable-auth.md) | accepted | 2026-11-15 |
| [0019](0019-tech-stack.md) | [技術の選定：Python と uv、FastAPI、React、SQLite](0019-tech-stack.md) | accepted | 2026-11-15 |
| [0020](0020-sqlite-checkpoints-restart-runs.md) | [状態はノードの切れ目ごとに書き、エージェントの実行は途中から再開しない](0020-sqlite-checkpoints-restart-runs.md) | accepted | 2026-11-15 |
| [0021](0021-wait-on-usage-limit.md) | [利用枠の上限では、戻る時刻まで待つ](0021-wait-on-usage-limit.md) | accepted | 2026-11-15 |
| [0022](0022-stop-on-repeated-failure.md) | [同じ失敗が 2 回続いたら止め、人の確認待ちにする（フィンガープリント）](0022-stop-on-repeated-failure.md) | accepted | 2026-11-15 |
| [0023](0023-tests-must-fail-first.md) | [テストを先に書き、実装の前に落ちることをゲートで確かめる](0023-tests-must-fail-first.md) | accepted | 2026-11-15 |
| [0024](0024-stacked-prs.md) | [依存するタスクはスタックド PR で進める](0024-stacked-prs.md) | accepted | 2026-11-17 |
| [0025](0025-runner-is-merge-gate.md) | [マージの関門はブランチ保護ではなくランナーが持つ](0025-runner-is-merge-gate.md) | accepted | 2026-11-15 |
| [0026](0026-issues-as-progress-source.md) | [進み具合の正本は GitHub の Issue にする](0026-issues-as-progress-source.md) | accepted | 2026-11-15 |
| [0027](0027-same-process-for-products.md) | [開発の約束を、Application Creator が作るプロダクトにも当てはめる](0027-same-process-for-products.md) | accepted | 2026-11-15 |
| [0028](0028-deferred-work-as-issues.md) | [後の段に回すことは、回すと決めたその場で Issue にする](0028-deferred-work-as-issues.md) | accepted | 2026-11-15 |
| [0029](0029-md-source-html-generated-json-for-programs.md) | [文書は md を正本にし、人が読む HTML を作る。プログラムが検査するものは JSON](0029-md-source-html-generated-json-for-programs.md) | accepted | 2026-11-15 |
| [0030](0030-mac-job-inbox.md) | [Mac で動かすものは、つないだフォルダに依頼を置き、常駐の見張りが動かす（Mac の受け口）](0030-mac-job-inbox.md) | accepted | 2026-11-17 |
| [0031](0031-dependabot-merge-on-green.md) | [Dependabot の PR は CI が通ればマージし、落ちたら改善項目にする](0031-dependabot-merge-on-green.md) | accepted | 2026-11-18 |
| [0032](0032-rename-to-application-creator.md) | [名前を Baton から Application Creator に変える](0032-rename-to-application-creator.md) | superseded | 2026-12-08 |
| [0033](0033-loop-stop-safety.md) | [自動の仕事が回り続けない仕組み（止めるスイッチ・1 日の上限 5・ディスクの待ち・消えたリポジトリ）](0033-loop-stop-safety.md) | accepted | 2026-12-08 |
| [0034](0034-no-dependabot-for-adopted-repos.md) | [取り込んだリポジトリでは、Dependabot を既定で扱わない](0034-no-dependabot-for-adopted-repos.md) | accepted | 2026-12-08 |
| [0035](0035-separate-fixes-and-features.md) | [直しと機能の追加を分け、機能の追加は要件定義から流す](0035-separate-fixes-and-features.md) | accepted | 2026-12-08 |
| [0036](0036-cloud-neutral-infra-design.md) | [インフラの設計書はクラウドに依らない形で書く](0036-cloud-neutral-infra-design.md) | accepted | 2026-12-09 |
| [0037](0037-thirty-two-document-catalog.md) | [文書は 32 本の標準の型でそろえ、表の抜けをテストで止める](0037-thirty-two-document-catalog.md) | accepted | 2026-12-10 |
| [0038](0038-docs-freshness-ci.md) | [コードを変えた PR は、対応する文書も同じ PR で直す（文書の鮮度の CI）](0038-docs-freshness-ci.md) | accepted | 2026-12-10 |
| [0039](0039-slo-from-duckdb.md) | [人から見た 5 つの SLO を、記録から DuckDB で計算し、予算の減り方で知らせる](0039-slo-from-duckdb.md) | accepted | 2026-12-10 |
| [0040](0040-layered-packages-import-linter.md) | [コードを層に分け、import の向きを検査する](0040-layered-packages-import-linter.md) | accepted | 2026-11-15 |
| [0041](0041-collector-resident-port-14318.md) | [OTel Collector を常駐させ、Mac 側のポートは 14318 にする](0041-collector-resident-port-14318.md) | accepted | 2026-12-10 |
| [0042](0042-typed-api-v1.md) | [API は /api/v1 の型付きの 1 つにし、約束を OpenAPI で検査する](0042-typed-api-v1.md) | accepted | 2026-12-10 |
| [0043](0043-scoped-api-keys.md) | [API の鍵は入口ごとに read・operate・admin の範囲で出し、操作を記録する](0043-scoped-api-keys.md) | accepted | 2026-12-11 |
| [0044](0044-api-breaking-change-exceptions.md) | [API の壊す変更は、理由つきの例外の表で通す](0044-api-breaking-change-exceptions.md) | accepted | 2026-12-11 |
| [0045](0045-untrusted-text-in-role-prompts.md) | [どの役の指示にも、外から来た文の指示に従わない約束を入れる](0045-untrusted-text-in-role-prompts.md) | accepted | 2026-12-10 |
| [0046](0046-egress-proxy-allowlist.md) | [本物の役のコンテナの通信先を、許可リストのプロキシで絞る](0046-egress-proxy-allowlist.md) | accepted | 2026-12-10 |
| [0047](0047-pin-images-by-digest.md) | [役の土台のイメージと AWS Emulator の版を、ダイジェストと SHA-256 で固定する](0047-pin-images-by-digest.md) | accepted | 2026-12-10 |
| [0048](0048-hidden-acceptance-tests-primary-grader.md) | [外からの採点は、役に隠した受け入れテストを主にし、LLM の採点は参考にだけ使う](0048-hidden-acceptance-tests-primary-grader.md) | accepted | 2026-12-10 |
| [0049](0049-immutable-eval-suites.md) | [評価の問題のセットは版を付け、一度使ったら書き換えない](0049-immutable-eval-suites.md) | accepted | 2026-12-10 |
| [0050](0050-eval-on-current-plan.md) | [評価の実験は、今のプランの利用枠で回す](0050-eval-on-current-plan.md) | accepted | 2026-12-11 |
| [0051](0051-human-ratings-later.md) | [人の採点は、成果物がある程度できてから頼む](0051-human-ratings-later.md) | accepted | 2026-12-11 |
| [0052](0052-keep-service-port.md) | [常駐の画面のポートは、一度決まったら同じものを使い続ける](0052-keep-service-port.md) | accepted | 2026-12-11 |
| [0053](0053-auto-clean-caches.md) | [消してよいキャッシュは自動で消し、空きを Mac に返す](0053-auto-clean-caches.md) | accepted | 2026-12-11 |
| [0054](0054-human-on-the-loop-merges.md) | [Human on the Loop：Application Creator 自身の PR は、CI が通れば Claude の判断でマージする](0054-human-on-the-loop-merges.md) | accepted | 2026-12-10 |
| [0055](0055-tests-wrong-return-path.md) | [実装役が「テストが誤り」と返したら、テスト作成役に戻す](0055-tests-wrong-return-path.md) | accepted | 2026-11-17 |
| [0056](0056-exclusive-task-groups.md) | [同じファイルを書き換えそうなタスクは、並べて動かさない組（exclusive）にする](0056-exclusive-task-groups.md) | accepted | 2026-11-18 |
| [0057](0057-server-runner-separate.md) | [サーバーとランナーを別のプロセスにし、サーバーがランナーを見張って起こし直す](0057-server-runner-separate.md) | accepted | 2026-11-17 |
| [0058](0058-adr-for-every-decision.md) | [設計の判断をしたら、その場で ADR を 1 枚書く](0058-adr-for-every-decision.md) | accepted | 2026-12-12 |
| [0059](0059-rename-local-folders.md) | [Mac の作業ツリーと常駐の置き場所を、新しい名前のフォルダに移す](0059-rename-local-folders.md) | superseded | 2026-12-12 |
| [0060](0060-agent-runs-in-claude-code-cloud.md) | [役（エージェント）の実行を Claude Code のクラウドのセッションに移す](0060-agent-runs-in-claude-code-cloud.md) | accepted | 2026-12-12 |
| [0061](0061-rename-to-buildia.md) | [名前を Application Creator から Buildia に変える](0061-rename-to-buildia.md) | accepted | 2026-12-12 |
| [0062](0062-delete-unused-trial-repos.md) | [使っていない試しのアプリの GitHub リポジトリを自動で消す](0062-delete-unused-trial-repos.md) | accepted | 2026-12-13 |
| [0063](0063-anonymous-commit-emails.md) | [コミットのメールアドレスを noreply に限り、CI で確かめる](0063-anonymous-commit-emails.md) | accepted | 2026-12-13 |
| [0064](0064-software-factory-charter-profiles-delivery.md) | [全方位のソフトウェアファクトリーにする。共通の約束（憲章）＋種類ごとの型＋すぐ使える配達](0064-software-factory-charter-profiles-delivery.md) | superseded | 2026-12-14 |
| [0065](0065-versioned-profiles-in-buildia.md) | [型（プロファイル）は Buildia の本体に版つきで置き、憲章のすべての約束に確かめ方を書かせる](0065-versioned-profiles-in-buildia.md) | accepted | 2026-12-14 |
| [0066](0066-runner-places-the-profile.md) | [型はランナーが置き、土台役は型のとおりに埋めるだけにする](0066-runner-places-the-profile.md) | accepted | 2026-12-14 |
| [0067](0067-delivery-caddy-per-name-private-by-default.md) | [配達は Caddy 1 つが名前で道を分け、既定で鍵をかけ、台帳から設定を作り直す](0067-delivery-caddy-per-name-private-by-default.md) | accepted | 2026-12-15 |
| [0068](0068-mobile-portal.md) | [待ち時間に共通ポータル内ですぐ使える小さな Web コンテンツを優先する](0068-mobile-portal.md) | accepted | 2026-12-17 |
| [0069](0069-portal-design.md) | [許可部品で作品を作り、複数台の進行をサーバーでそろえる](0069-portal-design.md) | accepted | 2026-12-18 |
| [0070](0070-native-creation-flow.md) | [ネイティブアプリで持ち時間に合わせてゲームを組み立てる](0070-native-creation-flow.md) | accepted | 2026-12-18 |
| [0071](0071-portal-api.md) | [利用者のパズル API を開発基盤から分ける](0071-portal-api.md) | accepted | 2026-12-18 |
| [0072](0072-puzzle-composer.md) | [海賊の1問で生成AIに許可部品の組合せを提案させる](0072-puzzle-composer.md) | accepted | 2026-12-18 |
| [0073](0073-puzzle-inference.md) | [開発時に海賊の1問を小型モデルで実測する](0073-puzzle-inference.md) | accepted | 2026-12-21 |
| [0074](0074-puzzle-grammar.md) | [海賊の1問で成立する組だけを生成する](0074-puzzle-grammar.md) | accepted | 2026-12-21 |
| [0075](0075-island-components.md) | [4人の島探しで全経路を検査し、初回の時間枠を共有する](0075-island-components.md) | accepted | 2026-12-21 |
| [0100](0100-thin-clients-from-openapi.md) | [入口が使う「薄い客」を OpenAPI から作り、外に配る SDK は作らない](0100-thin-clients-from-openapi.md) | accepted | 2026-12-12 |
| [0101](0101-screen-design-principles.md) | [画面は、世の中で確かめられた UI・UX の原則に沿って作り直す](0101-screen-design-principles.md) | accepted | 2026-12-12 |
| [0102](0102-cli-and-mcp-from-operations.md) | [CLI のコマンドと MCP の道具は、OpenAPI の操作 1 つから 1 つずつ作る](0102-cli-and-mcp-from-operations.md) | accepted | 2026-12-12 |
| [0103](0103-settings-and-keys-through-the-api.md) | [画面でしか変えられなかった設定と鍵も、API の操作にする](0103-settings-and-keys-through-the-api.md) | accepted | 2026-12-12 |
| [0104](0104-one-state-connection-behind-a-lock.md) | [状態の DB の 1 つの接続を、ロックで順に使う](0104-one-state-connection-behind-a-lock.md) | accepted | 2026-12-12 |
| [0105](0105-favicon.md) | [ファビコンは SVG を正本にし、明暗を SVG の中で切り替える](0105-favicon.md) | accepted | 2026-12-12 |
| [0106](0106-read-telemetry-incrementally.md) | [品質と費用・評価の画面は、観測の記録の増えた分だけを読む](0106-read-telemetry-incrementally.md) | accepted | 2026-12-12 |
| [0107](0107-retention.md) | [記録に残す期間を決め、受け口の片付けで消す](0107-retention.md) | accepted | 2026-12-12 |
| [0108](0108-hub-and-status-bar-from-evertome.md) | [アプリの画面に、概要のハブと上の状態の帯を置き、左の案内を仕事の流れの順にする](0108-hub-and-status-bar-from-evertome.md) | accepted | 2026-12-14 |
| [0109](0109-chest-webview.md) | [宝箱の画面をネイティブアプリ内の専用 WebView で開く](0109-chest-webview.md) | accepted | 2026-12-18 |
| [0110](0110-native-portal.md) | [海賊の1問の親アプリと宝箱を同じ Expo プロジェクトで動かす](0110-native-portal.md) | accepted | 2026-12-18 |
| [0111](0111-compact-chest.md) | [横向きの宝箱は読み込み中の高さで操作できるようにする](0111-compact-chest.md) | accepted | 2026-12-18 |
| [0112](0112-safe-guidance.md) | [依頼の原文は本人が編集する入力欄だけに残す](0112-safe-guidance.md) | accepted | 2026-12-18 |
| [0113](0113-chest-assets.md) | [宝箱の絵を同梱前に照合し、遊ぶ間は固定する](0113-chest-assets.md) | accepted | 2026-12-18 |
| [0114](0114-native-islands.md) | [4人の島探しで親が時間と操作を管理し、地図だけを渡す](0114-native-islands.md) | accepted | 2026-12-21 |
| [0115](0115-island-handoff.md) | [島の通信と描画の期限を分け、交代の連打を防ぐ](0115-island-handoff.md) | accepted | 2026-12-21 |
| [0116](0116-island-focus.md) | [島の交代時に次の人の見出しから操作を始める](0116-island-focus.md) | accepted | 2026-12-21 |
