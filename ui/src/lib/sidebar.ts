import { useCallback, useEffect, useState } from "react";

// 左のペインの幅とたたんだ状態。ブラウザ（localStorage の ac.sidebar）に覚える（docs/screens.md#principles）
export const SIDEBAR = { min: 200, max: 400, initial: 240, collapsed: 56, step: 16 } as const;
const KEY = "ac.sidebar";

type State = { width: number; collapsed: boolean };

export function clampWidth(w: number): number {
  return Math.round(Math.min(SIDEBAR.max, Math.max(SIDEBAR.min, w)));
}

export function readSidebar(raw: string | null): State {
  try {
    const v = JSON.parse(raw ?? "") as Partial<State>;
    return {
      width: typeof v.width === "number" && Number.isFinite(v.width) ? clampWidth(v.width) : SIDEBAR.initial,
      collapsed: v.collapsed === true,
    };
  } catch {
    return { width: SIDEBAR.initial, collapsed: false };
  }
}

export function useSidebar() {
  const [state, setState] = useState<State>(() => readSidebar(localStorage.getItem(KEY)));
  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify(state));
  }, [state]);
  const setWidth = useCallback((w: number) => setState({ width: clampWidth(w), collapsed: false }), []);
  const toggle = useCallback(() => setState((s) => ({ ...s, collapsed: !s.collapsed })), []);
  return { ...state, setWidth, toggle };
}

// 狭い画面（768px 未満）では、左のペインを引き出しにする
export function useNarrow(): boolean {
  const query = "(max-width: 767px)";
  const [narrow, setNarrow] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return narrow;
}
