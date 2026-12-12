---
title: 'ADR 0029：文書は md を正本にし、人が読む HTML を作る。プログラムが検査するものは JSON'
kicker: APPLICATION CREATOR · 設計判断の記録（ADR）
numbered: false
status: accepted
date: '2026-11-15'
meta:
  - [状態, 'accepted']
  - [決めた日, '2026-11-15']
  - [書いた日, '2026-12-12（あとから書き起こした。当時の比べた記録が無い案は、文書と PR から分かる範囲で書いた）']
  - [出典, '[文書の一覧](../documents.md#rules)・[CLAUDE.md](https://github.com/hrt-0522/application-creator/blob/main/CLAUDE.md)']
  - [一覧, '[設計判断の記録（ADR）](README.md)']
---

{#background}
## 背景

人は要件定義書や設計書を HTML で読みたい（md は見にくい）。AI は md の方が読み書きしやすい。プログラムが検査するものは、決まった形が要る。

{#decision}
## 決めたこと

人と AI が読む文書は md を正本にし、人が読む HTML は `tools/build_docs.py` で作って 1 つのサイトにまとめる。HTML を手で直さない。AI だけが読む文書（`notes/` など）は md だけ。プログラムが検査するものは JSON にし、pydantic のモデルから JSON Schema を作る。プロダクトにも同じ形を持たせる。

{#alternatives}
## 選ばなかったもの

- HTML を正本にして手で書く：AI が直しにくく、差分も読みにくい
- md だけにする：人が読みにくい

{#reasons}
## 理由

正本を 1 つにし、ほかは決まった手順で作れば、ずれない。CI が `--check` で作り直しの漏れを止める。

{#consequences}
## 影響

- md を直したら、HTML も作り直して一緒にコミットする
- 図は SVG のまま持つ（人が直したいときは指示して作り直す）
