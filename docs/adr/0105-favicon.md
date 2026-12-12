---
title: 'ADR 0105：ファビコンは SVG を正本にし、明暗を SVG の中で切り替える'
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

画面にファビコンが無く、ブラウザのタブで Application Creator の画面を見分けにくかった（#184）。人から「適当に作って」と頼まれた。

{#decision}
## 決めたこと

- しるしは「A」の 2 本の脚と、横棒の代わりの積み木。地は画面の主の色（`accent`）の角丸の四角
- 正本は `ui/public/favicon.svg` 1 枚。暗いときの色は SVG の中の `@media (prefers-color-scheme: dark)` で切り替える
- 古いブラウザとブックマーク向けに `favicon.ico`（16・32・48 の PNG を入れる）、ホーム画面向けに `apple-touch-icon.png`（180）を置く。どちらも SVG から `tools/build_favicon.py`（Playwright の Chromium で描く）で作り、コミットする
- サーバーはこの 3 つの名前だけを鍵なしで返す（ログインの前のタブにも出すため）。決まった名前だけにし、`static/` 全体は開けない

{#alternatives}
## 選ばなかったもの

- **PNG だけ**：大きさごとに作り直しが要り、暗いタブで沈む色を替えられない
- **ウェブアプリの manifest（PWA）まで作る**：入れて使う形にする予定は今は無い。要るときに足す
- **`static/` を丸ごと鍵なしで開ける**：画面の外のファイルが増えたときに、意図せず見せてしまう
- **画像を作る道具（Pillow・ImageMagick）を足す**：依存が増える。ICO は PNG を並べるだけの形なので、標準の `struct` で書ける

{#reasons}
## 理由

- 今のブラウザ（Chrome・Edge・Firefox・Safari）は SVG のファビコンを読み、SVG の中の `prefers-color-scheme` も効く
- 16px でも読めるよう、線は太め（32 の中で 3.4）にし、細かい形を入れない
- 色は画面のトークンと同じ青にし、画面と同じものだと分かるようにする

{#consequences}
## 影響

- しるしを変えるときは `favicon.svg` を直し、`tools/build_favicon.py` を動かして ICO と PNG も作り直す
- `tests/server/test_favicon.py` が、鍵なしで返ること・型・大きさ・index.html から指していることを確かめる
