import { useEffect, useState } from "react";
import { postJson, type Session } from "../lib/api";
import { rootApi } from "../lib/base";
import { navigate } from "../lib/router";
import { Title } from "./ui";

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
    <>
      <Title>ログイン</Title>
      <p className="text-sm text-slate-600" data-testid="login-note">
        {note}
      </p>
    </>
  );
}
