import { api } from "../lib/base";
import { useEffect, useRef, useState } from "react";
import { useVersion } from "../lib/api";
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
      fetch(api(`/api/log?offset=${offset.current}`))
        .then((r) => r.json() as Promise<{ text: string; offset: number }>)
        .then((d) => {
          offset.current = d.offset;
          if (d.text) setText((t) => t + d.text);
        })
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
      <pre className="whitespace-pre-wrap break-all rounded bg-slate-900 p-4 font-mono text-xs leading-5 text-slate-100">
        {text || "（まだありません）"}
      </pre>
    </>
  );
}
