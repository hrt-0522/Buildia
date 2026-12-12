import { useEffect, useState } from "react";
import { postJson, type Session } from "../lib/api";
import { rootApi } from "../lib/base";
import { navigate } from "../lib/router";
import { Icon } from "../components/Icon";

// ログイン（docs/api.md#keys）：/login#<鍵> を開くと、鍵を HttpOnly のクッキーに替える。
// # の後ろはサーバーへ送られない。読んだらすぐ URL から消す（履歴に鍵を残さない）
export function LoginPage() {
  const [note, setNote] = useState("ログインしています…");
  useEffect(() => {
    const key = window.location.hash.slice(1);
    window.history.replaceState(null, "", "/login");
    if (!key) {
      setNote("ログインの URL（/login#…）を開いてください。鍵は受け口で作ります。");
      return;
    }
    postJson<Session>(rootApi("/session"), { key })
      .then(() => navigate("/", true))
      .catch((e: unknown) => setNote(`ログインできませんでした：${String(e)}`));
  }, []);
  return (
    <main className="grid min-h-dvh place-items-center bg-bg p-6">
      <div className="w-full max-w-sm rounded-lg border border-border bg-surface p-6 shadow-sm">
        <div className="flex items-center gap-2 text-accent">
          <Icon name="key" size={18} />
          <h1 className="text-base font-semibold text-fg">Application Creator にログイン</h1>
        </div>
        <p className="mt-3 text-[13px] text-muted" data-testid="login-note" aria-live="polite">
          {note}
        </p>
      </div>
    </main>
  );
}
