# 1人と4人の宝探しを頼んで遊ぶネイティブアプリ

iOS・Android 共通の Expo プロジェクト。親は `index.ts`、`App.tsx`、`portal.ts`、`api.ts`。宝箱は `ChestWebView.tsx`、4人の地図は `IslandWebView.tsx` で開く。
[ADR 0110](../../docs/adr/0110-native-portal.md)、[宝箱の隔離方針](../../docs/adr/0109-chest-webview.md)、[実 API の仕様](../../docs/basic-design.md#puzzle-api)を参照。

## 開発時の起動

Node.js 24、npm、uv と Python 3.12 を使う。リポジトリのルートから API を1プロセス起動する。

```sh
uv sync --locked
uv run uvicorn buildia.portal_api:app --host 127.0.0.1 --port 8791 --workers 1 --no-access-log
```

同じマシンの別のシェルで Metro を起動する。Cloud のように開発ツールの画面がない場合は先に `export EXPO_UNSTABLE_HEADLESS=1 EXPO_NO_TELEMETRY=1 EXPO_OFFLINE=1` を設定する。

```sh
cd mobile/webview
npm ci
EXPO_PUBLIC_PORTAL_ORIGIN=http://127.0.0.1:8791 npm start
```

Metro は localhost の8090番を使う。SDK 58 対応の Expo Go がある iOS シミュレータでは起動後に i を押す。Android エミュレータでは先に `adb reverse tcp:8791 tcp:8791` と `adb reverse tcp:8090 tcp:8090` を通し、a を押す。外部への公開やアカウントは不要。Cloud 単独では Metro の起動まで確認できる。

接続先はビルド時の公開設定。鍵を入れない。通常は管理する HTTPS のドメインと任意のポートのみ。末尾のスラッシュ、パス、資格、クエリは付けない。開発時だけ localhost、127.0.0.1、[::1] も使える。変更後は Metro を再起動して再読み込みする。未設定でも書き出せるが、画面に設定エラーが出て送信できない。配布用には信頼する接続先を設定し直してビルドする。

「1人で海賊の宝探しパズルを1問」と入力するか依頼例を選び、「希望を送る」を押す。星か月の箱を選ぶ。めくる場合は決定を押す。正誤を見て閉じる。途中で終了しても入力は残る。編集と再依頼では5分の総枠を引き継ぐ。

未対応の希望を送ると、[固定の案内と編集欄](../../docs/adr/0112-safe-guidance.md)に戻る。下書きを直すか「例に変更」を選び、内容を見てから「希望を送る」を押す。通信断や生成失敗の後は「もう一度頼む」で同じ内容を再送できる。

## 4人の地図

[遊び方](../README.md)と[親側の手順](../../docs/basic-design.md#native-islands)を参照。4人用も同じ API プロセスに接続する。予約と操作には SDK 58 対応の expo-crypto の getRandomValues を使う。取得できなければ開かない。時間枠や資格は端末に永続化しない。アプリの再起動後は再開できない。

`../islands/art.js` はこの作品のために描いた動物・植物各5種と海、島の SVG で、外部素材を使わず同梱配布できる。`bundle-islands.mjs` で絵、CSS、画面処理の SHA-256 を固定する。変更時には全ての印、タップ面と配置、通信と保存の遮断を再検査してからハッシュを更新する。生成した `islandBundle.ts` はコミットしない。宝箱の再配布条件は変わらない。

## 検査

ルートで `uv sync --locked` を済ませる。Linux の例を示す。

```sh
cd mobile/webview
npm ci
npm run typecheck
BUILDIA_CHROMIUM=/usr/bin/chromium npm test
EXPO_NO_TELEMETRY=1 EXPO_OFFLINE=1 npm run export
npm audit
```

書き出しは `dist/metadata.json` が指す両 OS の Hermes バンドルの存在とサイズを検査する。
結合試験ではルートの `.venv/bin/python` でループバックに実 API を起動する。親の通信処理を Node の fetch で動かし、React のテスト環境で OS 部分を置き換え、実際の同梱 HTML をオフライン Chromium で操作する。

実推論での確認は [開発用の手順](../../notes/puzzle-benchmark.md) に従い、推論先を起動してから `BUILDIA_CHROMIUM=/usr/bin/chromium npm run test:local` を実行する。通常の `npm test` は実モデルを使わない。

[小さい画面の回帰試験](../../docs/adr/0111-compact-chest.md)では、WebView の表示領域を縦390×620・320×404、横568×150・568×152・480×128・480×120 CSS ピクセルに固定する。
各寸法で並べる・めくるの正解と不正解を試す。ボタンは縦横44以上で、画面外へのはみ出しや重なりがないことを確かめる。自動スクロールを使わず中心座標をタップし、判定を見て閉じ、元の入力に戻るまで確認する。

島は縦390×620・320×404、横568×180・480×150・480×120で交代から入力復帰まで通す。各寸法で「渡す」を同じ位置で3回タップし、受け取り画面に留まることを確かめる。交代するたびに、3連打後のフォーカスが次の人の見出しにあることを確認する。2人目から3人目への交代では Tab を1回押して「受け取った」に移り、Enter で次の調査に進む。他の交代ではタッチで受け取る。320×404では最終回答を確定した直後に応答を落とし、同じ本文を再送する。自動タップの所要時間と実際に4人で遊ぶ時間は別に測る。

P-12・13 は危険な指示、性的な強要、個人情報の要求を表す試験用の文で確認する。入力拒否後は例に変更して判定まで進む。配布前は試験用プロセスで生成した手掛かりを、端末側は受け取った手掛かりを差し替える。入力検査と出力検査を別々に停止し、復旧後も本人の送信を待つことを確かめる。

端末では `index.ts` の `measurements` に直近200件を保持する。open は各送信から操作可能まで、answer は回答から反映まで。試行 ID で照合し、再送、失敗、中断も数える。本文・答え・資格は保存しない。端末での計測、実タップ、読み上げ、キーボード、戻る操作、隔離と権限、署名ビルドは未確認。

Chromium が別の場所にあればその実行ファイルを指定する。Playwright に対応する Chromium がインストール済みなら指定を省ける。
`npm ci` の prepare と型検査・試験の直前に `npm run bundle` が走る。
`../chest/` の HTML、CSS、島の SVG、JS と `bridge.js` から、単一 HTML を格納した `bundle.ts` を生成する。
どこから起動しても、同梱元は `bundle.mjs` の位置を基準に読む。検査前に同じフォルダの `bundle.ts` だけを取り除き、合格したときだけそこに書き出す。
生成物はコミットしない。親の Metro ビルド前にもこの生成を行い、React とネイティブ依存は親と同じ実体を使う。
CI でも同じ検査を行う。

## 宝箱の絵を変更するとき

[台帳](../chest/assets.json)の版1は [#275 の記録](../../docs/handoff/20261218T105952Z-275-codex.md) に基づく。表示と加工は内部検証での配置と合成に限り、再配布には使わない。[ADR 0113](../../docs/adr/0113-chest-assets.md) を参照。

現在の同梱で許すのは、海賊の1問の内部試験用に、確認済みの箱に月か星を重ね、島または無地の背景で表示すること。試験用の単一 HTML と両 OS の Hermes バンドルを書き出せる。台帳の `redistribute` は `false` に固定し、変更すると同梱に失敗する。

外部への再配布許諾は未確認。素材単体も、絵を含む HTML・バンドル・アプリも公開や第三者への配布には使わない。同梱検査は出力後のコピーや配布を防ぐ機能を持たない。外部に配る前に権利と利用条件の確認が必要になる。

変更時は出所と利用範囲、絵と参照先、合成結果を確認する。台帳の版と対象ファイルの SHA-256、次に `bundle.mjs` の台帳の SHA-256 を更新する。橋渡しを変更した場合はそのハッシュも確認する。ハッシュはファイルのバイト列から求める。検査後に上記の試験と書き出しをやり直す。島のファイルがない場合だけ無地になる。

## 親側の契約

`ChestWebView.tsx` の名前付き export を使う。親は有効な試行と検査合格を確認してから、表示領域を確保してマウントする。
例の `problem`、`mode` と各関数は親が用意する。

```tsx
const chest = useRef<ChestHandle>(null);
return (
  <ChestWebView
    ref={chest}
    problem={problem}
    mode={mode}
    onReady={recordReady}
    onChoose={submitMove}
    onClose={leaveAttempt}
    onFailure={showFailure}
  />
);
```

- `problem: Problem` は #271 の Puzzle 版1の復号済みデータ。生 JSON の重複キーや整数の表記は復号前に通信側で検査する。鍵、依頼文、解答、得点は含めない。`mode` は `pair`（並べる）か `flip`（めくって決定）。
- `onReady(attempt)` は画面の初期化後、描画を待って操作対象の位置と有効状態を確かめた時に1回だけ呼ぶ。実際のタップを伴う P-16 の計測は両 OS で別途行う。
- `onChoose(move)` の `Move` は `{attempt, operation, choice}`。操作 ID は小文字16進32桁、選択は `left` か `right`。親はこの3項目を #277 側に渡す。再送時も同じ値を使う。認証、期限、手番、直列化、正誤の確定はサーバー側が担う。
- `chest.current?.result({...move, correct})` にはサーバーが返した照合用3項目と真偽値だけを渡す。直近の選択で古い応答を上書きしない。戻り値 true は送信を受け付けたことを表す。不一致、重複、終了後は false。起動と判定の画面への反映はそれぞれ10秒で応答を打ち切る。サーバー通信の時間切れは親で管理する。
- `onApplied()` は判定を同梱画面に反映したときに呼ぶ。
- `onClose(attempt)` または `onFailure(reason)` で親は試行を無効にし、部品を外す。理由は入力不正 `invalid`、画面の応答待ち `timeout`、橋渡し失敗 `bridge`、読み込み失敗・プロセス停止など `webview`。中断時も破棄する。試行中は問題と操作を固定し、再試行には新しい ID を使う。

## 隔離の範囲

同梱した静的 HTML のみを `about:blank` で開く。インラインのコードと CSS はハッシュで限定し、画像はデータ URL に限る。
WebView の `postMessage` で JSON を渡す。フレームは CSP で遮断する。AndroidX の不透明な送信元は文字列 `null` になるため、Android のメッセージに限って許容する。送信元の値や ID を認証には使わない。

Chromium では実際の同梱 HTML を使い、ネイティブ側は React で OS と WebView を模擬する。
両 OS の実機試験は未実施。アプリへの組み込み時は外部アプリ起動、通信、ポップアップ、ファイル、カメラ・マイク、保存領域の共有がないことと、停止時の復帰経路も確かめる。特に Android ではアプリ側の権限を最小限にし、同梱コード以外を一切読み込ませない。
