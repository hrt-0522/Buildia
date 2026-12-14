import { type ReactNode, useEffect, useState } from "react";
import { Shell } from "./components/Shell";
import { ToastProvider } from "./components/Toast";
import { type Failure, getJson, type Session, useList } from "./lib/api";
import { productOf, rootApi } from "./lib/base";
import { usePath } from "./lib/router";
import { EvaluationPage } from "./pages/EvaluationPage";
import { FailuresPage } from "./pages/FailuresPage";
import { FeaturesPage } from "./pages/FeaturesPage";
import { ImprovementsPage } from "./pages/ImprovementsPage";
import { InterviewPage } from "./pages/InterviewPage";
import { InterviewsPage } from "./pages/InterviewsPage";
import { KeysPage } from "./pages/KeysPage";
import { LoginPage } from "./pages/LoginPage";
import { LogPage } from "./pages/LogPage";
import { MetricsPage } from "./pages/MetricsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProductsPage, useProducts } from "./pages/ProductsPage";
import { ProposalsPage } from "./pages/ProposalsPage";
import { QualityPage } from "./pages/QualityPage";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TasksPage } from "./pages/TasksPage";
import { TracesPage } from "./pages/TracesPage";
import { Loading } from "./pages/ui";
import { WaitingPage } from "./pages/WaitingPage";
import { EmptyState } from "./components/States";
import { ProductStatus } from "./components/ProductStatus";

// 画面は「答える問い」で分ける（観測と評価の基盤 #114、画面設計書 docs/screens.md）
function page(path: string): ReactNode {
  if (path === "/") return <OverviewPage />;
  if (path === "/interviews") return <InterviewsPage />;
  if (path.startsWith("/interviews/"))
    return <InterviewPage interviewId={decodeURIComponent(path.slice("/interviews/".length))} />;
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
  if (path.startsWith("/runs/")) return <RunPage runId={decodeURIComponent(path.slice("/runs/".length))} />;
  if (path === "/traces") return <TracesPage />;
  if (path === "/log") return <LogPage />;
  if (path === "/settings") return <SettingsPage />;
  return <NotFound />;
}

function NotFound() {
  return (
    <EmptyState icon="search" title="この画面はありません">
      左の一覧か、⌘K で行き先を選んでください。
    </EmptyState>
  );
}

function useSession(enabled: boolean): Session | null {
  const [session, setSession] = useState<Session | null>(null);
  useEffect(() => {
    if (!enabled) return;
    getJson<Session>(rootApi("/session"))
      .then(setSession)
      .catch(() => setSession(null));
  }, [enabled]);
  return session;
}

// 失敗の数（左のナビのバッジ）。直っていないものだけ数える
function useOpenFailures(product: string | null): number {
  const { data } = useList<Failure>("/failures", product !== null);
  if (product === null || !data) return 0;
  return data.filter((f) => f.fixed_by === null).length;
}

export function App() {
  return (
    <ToastProvider>
      <Routes />
    </ToastProvider>
  );
}

function Routes() {
  const full = usePath();
  const { name, inner } = productOf(full);
  const login = full === "/login";
  const products = useProducts(!login);
  const session = useSession(!login);
  const failures = useOpenFailures(name);
  if (login) return <LoginPage />;
  const title = name ? (products.data?.products.find((p) => p.name === name)?.title ?? name) : null;
  const shell = {
    full,
    product: name ? { name, title: title ?? name } : null,
    inner: name ? inner : null,
    products: products.data?.products ?? [],
    session,
    fleetAlive: products.data?.fleet_alive ?? null,
    failures,
  };
  let body: ReactNode;
  if (name !== null)
    body = (
      <>
        <ProductStatus reload={products.reload} />
        {page(inner)}
      </>
    );
  else if (full === "/")
    body = products.data ? <ProductsPage data={products.data} reload={products.reload} /> : <Loading error={products.error} />;
  else if (full === "/keys") body = <KeysPage />;
  else body = <NotFound />;
  return <Shell {...shell}>{body}</Shell>;
}
