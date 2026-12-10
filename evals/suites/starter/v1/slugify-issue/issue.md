# slugify が - を重ねてしまう

`slugify("Hello  World")`（空白が 2 つ）が `hello--world` を返す。`hello-world` を期待する。

記号と空白が続くとき（`slugify("Hello, World!")`）も、`-` が重なる。

英数字以外の文字が続いたら、`-` を 1 つにまとめてほしい。前後の `-` は今のとおり付けない。
