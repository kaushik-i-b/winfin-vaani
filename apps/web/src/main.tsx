import "@salt-ds/theme/index.css";
import "@fontsource/open-sans/400.css";
import "@fontsource/open-sans/600.css";
import "@fontsource/open-sans/700.css";
import "@fontsource/noto-sans-devanagari/400.css";
import "@fontsource/noto-sans-kannada/400.css";
import "@fontsource/noto-sans-gujarati/400.css";
import "@fontsource/pt-mono/400.css";
import "./styles.css";

import { SaltProvider } from "@salt-ds/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./lib/store";
import { ActiveCalls, CallDetail, CallHistory } from "./pages/Calls";
import { AgentConfig, Intelligence, KnowledgeBase, Products } from "./pages/Configure";
import { AuditExplorer, Compliance, CostAnalytics, Reports } from "./pages/Govern";
import LiveCallStudio from "./pages/LiveCallStudio";
import Login from "./pages/Login";
import { Campaigns, Customers, Leads } from "./pages/Operate";
import Overview from "./pages/Overview";
import Playground from "./pages/Playground";
import { Administration, Integrations } from "./pages/System";

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

function Protected({ children }: { children: ReactNode }) {
  const token = useAuth((s) => s.token);
  const loc = useLocation();
  if (!token) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  return <>{children}</>;
}

const routes: [string, ReactNode][] = [
  ["/", <Overview />], ["/studio", <LiveCallStudio />], ["/active", <ActiveCalls />], ["/campaigns", <Campaigns />],
  ["/leads", <Leads />], ["/customers", <Customers />], ["/calls", <CallHistory />], ["/calls/:id", <CallDetail />],
  ["/intelligence", <Intelligence />], ["/playground", <Playground />], ["/products", <Products />],
  ["/agent", <AgentConfig />], ["/knowledge", <KnowledgeBase />], ["/compliance", <Compliance />],
  ["/audit", <AuditExplorer />], ["/costs", <CostAnalytics />], ["/reports", <Reports />],
  ["/integrations", <Integrations />], ["/admin", <Administration />],
];

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SaltProvider density="medium" mode="light">
      <QueryClientProvider client={qc}>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            {routes.map(([p, el]) => <Route key={p} path={p} element={<Protected>{el}</Protected>} />)}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </QueryClientProvider>
    </SaltProvider>
  </StrictMode>,
);
