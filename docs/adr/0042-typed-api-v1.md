---
title: 'ADR 0042：API は /api/v1 の型付きの 1 つにし、約束を OpenAPI で検査する'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-10'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-10']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[API の設計](../api.md)・[PR #148](https://github.com/hrt-0522/application-creator/pull/148)・[Issue #115](https://github.com/hrt-0522/application-creator/issues/115)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

画面のための API が、あちこちのパスに型なしで増えていた。画面以外（CLI・MCP）から使うにも、型と約束が要る。

{#decision}
## 決めたこと

API は `/api/v1` の 1 つにする。答えと送る中身の型は `server/schemas.py`。`tools/build_openapi.py` で `api/openapi.json` と画面の型を作り、コードと合っているかを CI で確かめる。画面は API の型だけで読む。v1 の中では足すだけにし、型を変えたいときは新しい項目を足して古い項目は deprecated で残す。誤りは Problem Details の形で返す。Spectral と oasdiff で検査する。

{#alternatives}
## 選ばなかったもの

- 型なしの JSON のまま：画面とサーバーがずれても気づかない
- 生成の道具 openapi-typescript を使う：TypeScript 7 と合わず、小さな自作にした

{#reasons}
## 理由

1 つの型から約束と画面の型を作れば、ずれない。壊す変更を CI が止めれば、画面以外の入口も安心して使える。

{#consequences}
## 影響

- 壊す変更が要るときの通し方は [ADR 0044](0044-api-breaking-change-exceptions.md)
- 鍵は [ADR 0043](0043-scoped-api-keys.md)
