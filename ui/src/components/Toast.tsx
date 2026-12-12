import { createContext, type ReactNode, useCallback, useContext, useState } from "react";
import { Icon } from "./Icon";

// 知らせ：操作の結果を右下に出す。うまくいったものは 5 秒で消え、失敗は閉じるまで残る
type Note = { id: number; tone: "good" | "bad"; text: string };
const Ctx = createContext<(tone: Note["tone"], text: string) => void>(() => undefined);

export function useToast() {
  return useContext(Ctx);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [notes, setNotes] = useState<Note[]>([]);
  const close = useCallback((id: number) => setNotes((ns) => ns.filter((n) => n.id !== id)), []);
  const show = useCallback(
    (tone: Note["tone"], text: string) => {
      const id = Date.now() + Math.random();
      setNotes((ns) => [...ns.slice(-3), { id, tone, text }]);
      if (tone === "good") window.setTimeout(() => close(id), 5000);
    },
    [close],
  );
  return (
    <Ctx.Provider value={show}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2">
        {notes.map((n) => (
          <div
            key={n.id}
            role={n.tone === "bad" ? "alert" : "status"}
            data-testid="toast"
            className="pointer-events-auto flex items-start gap-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-[13px] shadow-lg"
          >
            <Icon name={n.tone === "good" ? "check" : "alert"} size={16} className={n.tone === "good" ? "mt-0.5 text-good" : "mt-0.5 text-bad"} />
            <span className="min-w-0 flex-1 break-words">{n.text}</span>
            <button type="button" aria-label="知らせを閉じる" onClick={() => close(n.id)} className="text-muted hover:text-fg">
              <Icon name="x" size={14} />
            </button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}
