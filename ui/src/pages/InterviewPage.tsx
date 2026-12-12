import { type FormEvent, useState } from "react";
import { api } from "../lib/base";
import { type InterviewDetail, postJson, useApi } from "../lib/api";
import { clock } from "../lib/format";
import { Link } from "../lib/router";
import { interviewStatus } from "./InterviewsPage";
import { Loading, Title } from "./ui";

const SPEAKER: Record<string, { name: string; style: string }> = {
  human: { name: "あなた", style: "bg-accent text-accent-fg ml-8" },
  listener: { name: "聞き手", style: "bg-surface border border-border mr-8" },
  researcher: { name: "調査役（調べたこと）", style: "bg-wait-soft border border-wait/30 mr-8 text-xs" },
};

export function InterviewPage({ interviewId }: { interviewId: string }) {
  const { data, error } = useApi<InterviewDetail>(`/interviews/${encodeURIComponent(interviewId)}`);
  const [text, setText] = useState("");
  const [note, setNote] = useState<string | null>(null);
  if (!data) return <Loading error={error} />;
  const open = data.feature_id === null && !data.starting;
  const busy = data.status !== "waiting_input" && data.status !== "waiting_human";

  async function say(e: FormEvent) {
    e.preventDefault();
    try {
      await postJson(api(`/interviews/${interviewId}/messages`), { text });
      setText("");
      setNote(null);
    } catch (err) {
      setNote(`送れませんでした：${String(err)}`);
    }
  }

  async function start() {
    try {
      await postJson(api(`/interviews/${interviewId}/start`), {});
      setNote("始めました。ランナーが拾うと、機能の流れが動き出します。");
    } catch (err) {
      setNote(`始められませんでした：${String(err)}`);
    }
  }

  return (
    <>
      <Title note={<Link href="/interviews" className="text-accent hover:underline">要求定義の一覧へ</Link>}>{data.title}</Title>
      <p data-testid="interview-status" className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        {interviewStatus(data.status)}
        {data.feature_id && (
          <Link href="/features" className="text-accent hover:underline">
            機能 {data.feature_id} を見る
          </Link>
        )}
        {data.starting && <span className="text-muted">始める合図を送った（ランナーが拾うのを待っている）</span>}
      </p>
      <div className="grid gap-6 lg:grid-cols-2">
        <section aria-label="対話" className="min-w-0">
          <ol className="space-y-3">
            {data.messages.map((m, i) => {
              const s = SPEAKER[m.speaker] ?? { name: m.speaker, style: "bg-surface" };
              return (
                <li key={i} className={`rounded p-3 text-sm ${s.style}`}>
                  <div className="mb-1 text-xs opacity-70">
                    {s.name}・{clock(m.at)}
                  </div>
                  <div className="whitespace-pre-wrap break-words">{m.text}</div>
                </li>
              );
            })}
            {data.pending.map((t, i) => (
              <li key={`p${i}`} className={`rounded p-3 text-sm opacity-60 ${SPEAKER.human?.style}`}>
                <div className="mb-1 text-xs">あなた・送った（まだ聞き手に渡っていない）</div>
                <div className="whitespace-pre-wrap break-words">{t}</div>
              </li>
            ))}
          </ol>
          {open && (
            <form onSubmit={say} className="mt-4 space-y-2">
              <label className="block text-sm">
                <span className="mb-1 block font-medium">返事</span>
                <textarea
                  className="h-24 w-full rounded-lg border border-border-strong px-2 py-1.5"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  disabled={busy}
                  placeholder={busy ? "聞き手が答えるのを待っています" : ""}
                  required
                />
              </label>
              <button type="submit" className="rounded bg-accent px-3 py-1.5 text-sm text-accent-fg disabled:opacity-50" disabled={busy || !text}>
                送る
              </button>
            </form>
          )}
          {note && <p className="mt-2 text-sm text-muted">{note}</p>}
        </section>
        <section aria-label="要求書の下書き" className="min-w-0">
          <div className="mb-2 flex items-center justify-between gap-2">
            <h2 className="text-base font-bold">要求書の下書き</h2>
            {open && data.draft !== null && (
              <button
                type="button"
                onClick={start}
                disabled={busy}
                className={`rounded px-3 py-1.5 text-sm disabled:opacity-50 ${data.ready ? "bg-good text-accent-fg" : "border border-border-strong bg-surface"}`}
              >
                この要求書で始める
              </button>
            )}
          </div>
          {data.draft !== null && !data.ready && open && (
            <p className="mb-2 text-xs text-muted">聞き手は、まだ詰めたいことがあると言っています。</p>
          )}
          <pre className="max-h-[70vh] overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-surface p-3 text-sm">
            {data.draft ?? "（聞き手が最初の返事をすると、ここに出ます）"}
          </pre>
        </section>
      </div>
    </>
  );
}
