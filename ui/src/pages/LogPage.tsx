import { api } from "../lib/base";
import { useEffect, useRef, useState } from "react";
import { getJson, useVersion, type LogChunk } from "../lib/api";
import { Title } from "./ui";

export function LogPage() {
  const v = useVersion();
  const [text, setText] = useState("");
  const offset = useRef(0);
  const busy = useRef(false);
  const again = useRef(false);
  useEffect(() => {
    // 読んでいる途中に変わったら、読み終えてからもう一度読む（行を取りこぼさない）
    const read = () => {
      if (busy.current) {
        again.current = true;
        return;
      }
      busy.current = true;
      getJson<LogChunk>(api(`/log?offset=${offset.current}`))
        .then((d) => {
          offset.current = d.offset;
          if (d.text) setText((t) => t + d.text);
        })
        .catch(() => undefined) // 読めなければ、次の知らせでまた読む
        .finally(() => {
          busy.current = false;
          if (again.current) {
            again.current = false;
            read();
          }
        });
    };
    read();
  }, [v]);
  return (
    <>
      <Title note="ランナーが書く runner.log。新しい行は自動で足される。">ランナーのログ</Title>
      <pre className="whitespace-pre-wrap break-all rounded-lg bg-code-bg p-4 font-mono text-xs leading-5 text-code-fg">
        {text || "（まだありません）"}
      </pre>
    </>
  );
}
