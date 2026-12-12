import { type FormEvent, useState } from "react";
import { api } from "../lib/base";
import { type InterviewCreated, type InterviewSummary, postJson, useList } from "../lib/api";
import { Link, navigate } from "../lib/router";
import { Badge, Loading, Section, Title } from "./ui";

export const INTERVIEW_STATUS: Record<string, { label: string; tone: "busy" | "good" | "wait" | "plain" | "bad" }> = {
  waiting_runner: { label: "聞き手が読んでいる（ランナーが拾うのを待っている）", tone: "busy" },
  pending: { label: "聞き手が読んでいる", tone: "busy" },
  running: { label: "聞き手が考えている", tone: "busy" },
  waiting_input: { label: "あなたの番", tone: "wait" },
  waiting_human: { label: "止まった（聞き手が答えられなかった）", tone: "bad" },
  done: { label: "機能を始めた", tone: "good" },
};

export function interviewStatus(status: string) {
  const s = INTERVIEW_STATUS[status] ?? { label: status, tone: "plain" as const };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

export function InterviewsPage() {
  const { data, error } = useList<InterviewSummary>("/interviews");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [sending, setSending] = useState<string | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setSending("送っています…");
    try {
      const made = await postJson<InterviewCreated>(api("/interviews"), { title, text });
      navigate(`/interviews/${made.interview_id}`);
    } catch (err) {
      setSending(`送れませんでした：${String(err)}`);
    }
  }

  return (
    <>
      <Title note="新しい機能を、聞き手と対話して詰める。要求書ができたら「この要求書で始める」で、要件定義から main へのマージまで自動で進む。">
        要求定義
      </Title>
      <Section title="新しい対話">
        <form onSubmit={create} className="space-y-3 rounded-lg border border-border bg-surface p-4">
          <label className="block text-sm">
            <span className="mb-1 block font-medium">名前</span>
            <input
              className="w-full rounded-lg border border-border-strong px-2 py-1.5"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="例：テキストを数える CLI"
              required
              maxLength={200}
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block font-medium">最初の発言</span>
            <textarea
              className="h-28 w-full rounded-lg border border-border-strong px-2 py-1.5"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="何を作りたいか。分かっていることだけでよい。"
              required
            />
          </label>
          <div className="flex items-center gap-3">
            <button type="submit" className="rounded bg-accent px-3 py-1.5 text-sm text-accent-fg disabled:opacity-50" disabled={!title || !text}>
              対話を始める
            </button>
            {sending && <span className="text-sm text-muted">{sending}</span>}
          </div>
        </form>
      </Section>
      <Section title="これまでの対話">
        {!data ? (
          <Loading error={error} />
        ) : data.length === 0 ? (
          <p className="text-sm text-muted">まだありません。</p>
        ) : (
          <ul className="space-y-2">
            {data.map((i) => (
              <li key={i.interview_id} className="flex flex-wrap items-center gap-2 text-sm">
                <Link href={`/interviews/${i.interview_id}`} className="font-medium text-accent hover:underline">
                  {i.interview_id} {i.title}
                </Link>
                {interviewStatus(i.status)}
                {i.feature_id && <span className="text-muted">→ {i.feature_id}</span>}
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}
