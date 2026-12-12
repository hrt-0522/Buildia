# スパイク 1：Colima のコンテナで Agent SDK が動くか

基本設計書 14 節の最初の確かめ。プランのトークン（`CLAUDE_CODE_OAUTH_TOKEN`）で、コンテナの中の Agent SDK が動くかを見る。

| 記号 | 確かめること |
|---|---|
| A | トークンで認証でき、やり取りが成功する |
| B | 書いてよい場所の外への書き込みを、フックで拒否できる |
| C | 利用枠の情報（RateLimitEvent）がどう届くか |
| D | コンテナのメモリの最大の使用量 |

## 手順（Mac のターミナルで）

1. Colima と docker を入れる（入っていなければ）

   ```bash
   brew install colima docker
   ```

2. Colima を起こす（CPU 4、メモリ 4GB）

   ```bash
   colima start --cpu 4 --memory 4
   ```

3. 長期トークンを作り、キーチェーンに入れる

   ```bash
   claude setup-token
   security add-generic-password -a "$USER" -s baton-claude-oauth -w
   ```

   1 行目でブラウザが開くので、ログインすると `sk-ant-oat01-` で始まるトークンが出る。2 行目はパスワードを聞いてくるので、そのトークンを貼る（画面にも履歴にも残らない）。トークンはチャットに貼らない。

4. 確かめる

   ```bash
   cd ~/Private/Tech/Dev/application-creator
   ./spikes/01-agent-sdk-colima/run.sh
   ```

   出てきた JSON をそのまま Claude に貼る（トークンは含まれない）。

## 後片付け

```bash
docker rmi baton-spike-01
colima stop
```

トークンはこのあとも baton が使うので、キーチェーンに残しておく。
