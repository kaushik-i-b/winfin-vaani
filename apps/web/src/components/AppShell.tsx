import { Button } from "@salt-ds/core";
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/store";

export const NAV: { group: string; items: { to: string; label: string; perm?: string }[] }[] = [
  { group: "Operate", items: [
    { to: "/", label: "Executive Overview" },
    { to: "/studio", label: "Live Call Studio" },
    { to: "/active", label: "Active Calls" },
    { to: "/campaigns", label: "Campaigns" },
    { to: "/leads", label: "Leads" },
    { to: "/customers", label: "Customers", perm: "customers:read" },
  ] },
  { group: "Analyse", items: [
    { to: "/calls", label: "Call History" },
    { to: "/intelligence", label: "Conversation Intelligence" },
    { to: "/playground", label: "Voice Playground" },
  ] },
  { group: "Configure", items: [
    { to: "/products", label: "Loan Products" },
    { to: "/agent", label: "AI Agent Configuration" },
    { to: "/knowledge", label: "Knowledge Base" },
  ] },
  { group: "Govern", items: [
    { to: "/compliance", label: "Compliance Centre", perm: "audit:read" },
    { to: "/audit", label: "Audit Explorer", perm: "audit:read" },
    { to: "/costs", label: "Cost Analytics", perm: "costs:read" },
    { to: "/reports", label: "Reports", perm: "reports:read" },
    { to: "/integrations", label: "Integrations" },
    { to: "/admin", label: "Administration", perm: "admin:manage" },
  ] },
];

type Me = { app_mode: string; real_calls_enabled: boolean };

export function AppShell({ title, children, flush, actions }: { title: string; children: ReactNode; flush?: boolean; actions?: ReactNode }) {
  const { user, logout, can } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/api/auth/me"), staleTime: 60_000 });
  const live = useQuery({ queryKey: ["live"], queryFn: () => api<unknown[]>("/api/calls/live"), refetchInterval: 5000 });
  const sim = me.data?.app_mode === "simulation";
  return (
    <div className="wv-shell">
      <aside className={`wv-sidebar ${open ? "mobile-open" : ""}`} onClick={() => setOpen(false)}>
        <div className="wv-brand">
          <div className="w">WINFIN</div>
          <div className="v">Vaani</div>
          <div className="t">AI Voice Intelligence</div>
        </div>
        <nav className="wv-nav" aria-label="Main navigation">
          {NAV.map((g) => (
            <div key={g.group}>
              <div className="wv-nav-group">{g.group}</div>
              {g.items.filter((i) => !i.perm || can(i.perm)).map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/"} className={({ isActive }) => (isActive ? "active" : "")}>
                  {i.label}
                  {i.to === "/active" && (live.data?.length ?? 0) > 0 && <span className="badge">{live.data?.length}</span>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="wv-sidefoot">
          {user?.name} · {user?.role?.replace("_", " ")}
          <br />
          Synthetic demo data · fictional lenders
        </div>
      </aside>
      <div className="wv-main">
        <div className="wv-topbar">
          <Button className="menu-btn" appearance="transparent" onClick={() => setOpen(!open)} aria-label="Open navigation">☰</Button>
          <h1>{title}</h1>
          {actions}
          <span className="spacer" />
          {me.data && (
            <span className={`wv-mode ${sim ? "sim" : "real"}`} data-testid="app-mode">
              {sim ? "Simulation mode" : `${me.data.app_mode} mode`}
            </span>
          )}
          {me.data && !sim && (
            <span className={`pill ${me.data.real_calls_enabled ? "ok" : "neutral"}`}>
              Real calls {me.data.real_calls_enabled ? "enabled" : "disabled"}
            </span>
          )}
          <Button appearance="transparent" onClick={() => { logout(); nav("/login", { state: { from: loc.pathname } }); }}>Sign out</Button>
        </div>
        {sim && (
          <div className="wv-simbar">
            <b>SIMULATION MODE</b> — default deployment mode. Scripted customers, real conversation engine. Simulated
            calls and their timings are labelled and never reported as real measurements.
          </div>
        )}
        <main className={`wv-content ${flush ? "flush" : ""}`}>{children}</main>
      </div>
    </div>
  );
}

export function Panel({ title, sub, right, children, className, bodyClass, style, fill }: {
  title?: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; bodyClass?: string; style?: React.CSSProperties; fill?: boolean;
}) {
  return (
    <section className={`wv-panel ${fill ? "fill" : ""} ${className ?? ""}`} style={style}>
      {title && (
        <header>
          {title}
          {sub && <span className="sub">{sub}</span>}
          {right && <span className="right">{right}</span>}
        </header>
      )}
      <div className={bodyClass ?? "body"}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, testId }: { label: string; value: ReactNode; sub?: ReactNode; testId?: string }) {
  return (
    <div className="wv-panel wv-stat" data-testid={testId}>
      <div className="l">{label}</div>
      <div className="v">{value}</div>
      {sub && <div className="s">{sub}</div>}
    </div>
  );
}

export function StatusPill({ value }: { value?: string | null }) {
  const v = value ?? "—";
  const cls = /fail|error|blocked|rejected|opted|not_eligible|technical/.test(v)
    ? "err"
    : /callback|review|ringing|requested|warn|pending|incomplete|due|paused|degraded/.test(v)
      ? "warn"
      : /complete|connected|qualified|ok|ready|eligible|passed|transfer|valid|active|running|done/.test(v)
        ? "ok"
        : /simulat/.test(v) ? "warn" : "neutral";
  return <span className={`pill ${cls}`}>{v.replace(/_/g, " ")}</span>;
}
