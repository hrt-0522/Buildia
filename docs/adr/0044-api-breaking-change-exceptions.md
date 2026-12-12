---
title: 'ADR 0044：API の壊す変更は、理由つきの例外の表で通す'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-12-11'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-12-11']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[API の設計](../api.md#rules)・[PR #149](https://github.com/hrt-0522/application-creator/pull/149)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

鍵を入れた PR（#149）で、oasdiff が「鍵なしで呼べなくなった」を壊す変更として落とした。壊す変更が本当に要るときの通し方を決める必要があった。CI の検査を弱める変更は、自動の確認に止められたので人に聞いた。

{#decision}
## 決めたこと

壊す変更は、`api/breaking-changes.json` に規則・方法・パス・理由・PR 番号つきの行を足して通す（人の決定、2026-12-11）。行はその PR の中でだけ効く（`tools/check_api_breaking.py`）。人が壊すと決めたときだけ行を足す。

{#alternatives}
## 選ばなかったもの

- v2 を作る：使う人が 1 人の今は重い
- 人が CI を無視してマージする：記録が残らず、次の PR でも同じことが起きる

{#reasons}
## 理由

理由と PR が残り、その PR の外では効かないので、検査を弱めずに例外を持てる。

{#consequences}
## 影響

- ふだんは v1 の中で足すだけにする（[ADR 0042](0042-typed-api-v1.md)）
