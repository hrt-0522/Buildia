import { type AnchorHTMLAttributes, useEffect, useState } from "react";
import { withBase } from "./base";

// 小さな道案内（ページは十数個だけなので、外の部品に頼らない）
export function usePath(): string {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const on = () => setPath(window.location.pathname);
    window.addEventListener("popstate", on);
    return () => window.removeEventListener("popstate", on);
  }, []);
  return path;
}

// raw でなければ、今のアプリの頭を付ける（/p/<名前>/…）
export function navigate(href: string, raw = false) {
  window.history.pushState(null, "", raw ? href : withBase(href));
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo(0, 0);
}

export function Link({ href, raw, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; raw?: boolean }) {
  const to = raw ? href : withBase(href);
  return (
    <a
      href={to}
      {...rest}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
        e.preventDefault();
        navigate(to, true);
      }}
    />
  );
}
