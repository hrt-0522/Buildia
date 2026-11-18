import { Link, usePath } from "./lib/router";
import { FailuresPage } from "./pages/FailuresPage";
import { FeaturesPage } from "./pages/FeaturesPage";
import { ImprovementsPage } from "./pages/ImprovementsPage";
import { InterviewPage } from "./pages/InterviewPage";
import { InterviewsPage } from "./pages/InterviewsPage";
import { LogPage } from "./pages/LogPage";
import { MetricsPage } from "./pages/MetricsPage";
import { NowPage } from "./pages/NowPage";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { TasksPage } from "./pages/TasksPage";
import { TracesPage } from "./pages/TracesPage";
import { WaitingPage } from "./pages/WaitingPage";

const NAV = [
  { href: "/", label: "いま動いているもの" },
  { href: "/interviews", label: "要求定義" },
  { href: "/features", label: "機能" },
  { href: "/tasks", label: "タスクの図" },
  { href: "/waiting", label: "確認待ち" },
  { href: "/failures", label: "失敗" },
  { href: "/improvements", label: "改善項目" },
  { href: "/metrics", label: "メトリクス" },
  { href: "/runs", label: "実行の一覧" },
  { href: "/traces", label: "トレース" },
  { href: "/log", label: "ランナーのログ" },
];

function page(path: string) {
  if (path === "/") return <NowPage />;
  if (path === "/interviews") return <InterviewsPage />;
  if (path.startsWith("/interviews/"))
    return <InterviewPage interviewId={decodeURIComponent(path.slice("/interviews/".length))} />;
  if (path === "/features") return <FeaturesPage />;
  if (path === "/metrics") return <MetricsPage />;
  if (path === "/tasks") return <TasksPage />;
  if (path === "/waiting") return <WaitingPage />;
  if (path === "/failures") return <FailuresPage />;
  if (path === "/improvements") return <ImprovementsPage />;
  if (path === "/runs") return <RunsPage />;
  if (path.startsWith("/runs/")) return <RunPage runId={decodeURIComponent(path.slice("/runs/".length))} />;
  if (path === "/traces") return <TracesPage />;
  if (path === "/log") return <LogPage />;
  return <p className="text-slate-600">この画面はありません。</p>;
}

export function App() {
  const path = usePath();
  const current = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <aside className="sticky top-0 h-screen w-56 shrink-0 border-r border-slate-200 bg-white px-4 py-6">
        <Link href="/" className="block text-lg font-bold">
          baton
        </Link>
        <nav aria-label="画面" className="mt-6">
          <ol className="space-y-1">
            {NAV.map((n) => (
              <li key={n.href}>
                <Link
                  href={n.href}
                  aria-current={current(n.href) ? "page" : undefined}
                  className={`block rounded px-2 py-1.5 text-sm ${current(n.href) ? "bg-slate-900 text-white" : "hover:bg-slate-100"}`}
                >
                  {n.label}
                </Link>
              </li>
            ))}
          </ol>
        </nav>
      </aside>
      <main className="min-w-0 flex-1 px-10 py-8">
        <div className="max-w-5xl">{page(path)}</div>
      </main>
    </div>
  );
}
