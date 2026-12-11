import type { ReactNode } from "react";
import { productOf } from "./lib/base";
import { Link, usePath } from "./lib/router";
import { EvaluationPage } from "./pages/EvaluationPage";
import { FailuresPage } from "./pages/FailuresPage";
import { FeaturesPage } from "./pages/FeaturesPage";
import { ImprovementsPage } from "./pages/ImprovementsPage";
import { InterviewPage } from "./pages/InterviewPage";
import { InterviewsPage } from "./pages/InterviewsPage";
import { LoginPage } from "./pages/LoginPage";
import { LogPage } from "./pages/LogPage";
import { MetricsPage } from "./pages/MetricsPage";
import { NowPage } from "./pages/NowPage";
import { ProductsPage, useProducts } from "./pages/ProductsPage";
import { ProposalsPage } from "./pages/ProposalsPage";
import { QualityPage } from "./pages/QualityPage";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { TasksPage } from "./pages/TasksPage";
import { TracesPage } from "./pages/TracesPage";
import { Loading } from "./pages/ui";
import { WaitingPage } from "./pages/WaitingPage";

// 画面は「答える問い」で分ける（観測と評価の基盤、#114）
const NAV = [
  {
    title: "状態",
    question: "今だれが何を待っているか",
    items: [
      { href: "/", label: "いま動いているもの" },
      { href: "/waiting", label: "確認待ち" },
      { href: "/tasks", label: "タスクの図" },
      { href: "/features", label: "機能" },
      { href: "/interviews", label: "要求定義" },
      { href: "/improvements", label: "改善項目" },
    ],
  },
  {
    title: "トレース",
    question: "このタスクはなぜ落ちたか",
    items: [
      { href: "/failures", label: "失敗" },
      { href: "/traces", label: "トレース" },
      { href: "/runs", label: "実行の一覧" },
      { href: "/log", label: "ランナーのログ" },
    ],
  },
  {
    title: "品質と費用",
    question: "良くなっているか",
    items: [
      { href: "/quality", label: "品質と費用" },
      { href: "/metrics", label: "役ごとの数" },
    ],
  },
  {
    title: "評価",
    question: "どの設定が良いか",
    items: [
      { href: "/evaluation", label: "評価" },
      { href: "/proposals", label: "設定の直しの案" },
    ],
  },
];

function page(path: string) {
  if (path === "/") return <NowPage />;
  if (path === "/interviews") return <InterviewsPage />;
  if (path.startsWith("/interviews/"))
    return (
      <InterviewPage
        interviewId={decodeURIComponent(path.slice("/interviews/".length))}
      />
    );
  if (path === "/features") return <FeaturesPage />;
  if (path === "/metrics") return <MetricsPage />;
  if (path === "/quality") return <QualityPage />;
  if (path === "/evaluation") return <EvaluationPage />;
  if (path === "/proposals") return <ProposalsPage />;
  if (path === "/tasks") return <TasksPage />;
  if (path === "/waiting") return <WaitingPage />;
  if (path === "/failures") return <FailuresPage />;
  if (path === "/improvements") return <ImprovementsPage />;
  if (path === "/runs") return <RunsPage />;
  if (path.startsWith("/runs/"))
    return <RunPage runId={decodeURIComponent(path.slice("/runs/".length))} />;
  if (path === "/traces") return <TracesPage />;
  if (path === "/log") return <LogPage />;
  return <p className="text-slate-600">この画面はありません。</p>;
}

export function App() {
  const full = usePath();
  const { name, inner } = productOf(full);
  const products = useProducts(full !== "/login");
  if (full === "/login") {
    return (
      <Layout>
        <LoginPage />
      </Layout>
    );
  }
  // トップはアプリの一覧（1 つだけ見る形でも、そのアプリが 1 つ並ぶ）
  if (name === null && full === "/") {
    return (
      <Layout>
        {products.data ? (
          <ProductsPage data={products.data} reload={products.reload} />
        ) : (
          <Loading error={products.error} />
        )}
      </Layout>
    );
  }
  const title = name
    ? (products.data?.products.find((p) => p.name === name)?.title ?? name)
    : null;
  return (
    <Layout product={name ? { name, title: title ?? name } : null} path={inner}>
      {page(inner)}
    </Layout>
  );
}

function Layout({
  children,
  product = null,
  path = null,
}: {
  children: ReactNode;
  product?: { name: string; title: string } | null;
  path?: string | null;
}) {
  const current = (href: string) =>
    href === "/" ? path === "/" : path?.startsWith(href) === true;
  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <aside className="sticky top-0 h-screen w-56 shrink-0 overflow-y-auto border-r border-slate-200 bg-white px-4 py-6">
        <Link href="/" raw className="block text-lg font-bold">
          Application Creator
        </Link>
        {product && (
          <div
            className="mt-4 rounded bg-slate-100 px-2 py-2 text-sm"
            data-testid="current-product"
          >
            <p className="font-bold break-all">{product.title}</p>
            <p className="font-mono text-xs text-slate-500">{product.name}</p>
            <Link
              href="/"
              raw
              className="mt-1 block text-xs text-sky-700 underline"
            >
              アプリの一覧
            </Link>
          </div>
        )}
        {path !== null && (
          <nav aria-label="画面" className="mt-6 space-y-5">
            {NAV.map((group) => (
              <div key={group.title} data-testid={`nav-${group.title}`}>
                <p className="px-2 text-xs font-bold text-slate-700">
                  {group.title}
                </p>
                <p className="px-2 text-xs text-slate-500">{group.question}</p>
                <ol className="mt-1 space-y-1">
                  {group.items.map((n) => (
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
              </div>
            ))}
          </nav>
        )}
      </aside>
      <main className="min-w-0 flex-1 px-10 py-8">
        <div className="max-w-5xl">{children}</div>
      </main>
    </div>
  );
}
