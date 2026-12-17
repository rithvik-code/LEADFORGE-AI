import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  Activity,
  Database,
  FlaskConical,
  Inbox,
  LayoutDashboard,
  Menu,
  MessageSquare,
  RefreshCw,
  Settings,
  Sparkles,
  UserCheck,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import { api } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import { BrandLogo } from "../components/Logo";
import { ForgeAssistant } from "../components/ForgeAssistant";
import { friendlyError, titleCase } from "../utils/format";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/leads", label: "Lead Inbox", icon: Inbox },
  { to: "/qualification", label: "AI Qualification", icon: Sparkles },
  { to: "/conversations", label: "Conversations", icon: MessageSquare },
  { to: "/reviews", label: "Human Review", icon: UserCheck },
  { to: "/evaluation", label: "Evaluation Lab", icon: FlaskConical },
  { to: "/workflows", label: "Workflow Monitor", icon: Workflow },
  { to: "/system", label: "System Health", icon: Activity },
  { to: "/settings", label: "Settings", icon: Settings },
];

function routeTitle(pathname: string): { title: string; crumb: string } {
  if (pathname.match(/^\/leads\/[^/]+/)) return { title: "Lead Detail", crumb: "Lead Inbox / Lead Detail" };
  if (pathname.startsWith("/leads")) return { title: "Lead Inbox", crumb: "Workspace / Lead Inbox" };
  if (pathname.startsWith("/qualification")) return { title: "AI Qualification", crumb: "Workspace / AI Qualification" };
  if (pathname.startsWith("/conversations")) return { title: "Conversations", crumb: "Workspace / Conversations" };
  if (pathname.startsWith("/reviews")) return { title: "Human Review", crumb: "Workspace / Human Review" };
  if (pathname.startsWith("/evaluation")) return { title: "Evaluation Lab", crumb: "Intelligence / Evaluation Lab" };
  if (pathname.startsWith("/workflows")) return { title: "Workflow Monitor", crumb: "Intelligence / Workflow Monitor" };
  if (pathname.startsWith("/system")) return { title: "System Health", crumb: "Intelligence / System Health" };
  if (pathname.startsWith("/settings")) return { title: "Settings", crumb: "Platform / Settings" };
  return { title: "Overview", crumb: "Workspace / Overview" };
}

export function AppShell() {
  const location = useLocation();
  const toast = useToast();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const config = useApi((signal) => api.config(signal), []);
  const route = routeTitle(location.pathname);

  useEffect(() => {
    setSidebarOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    document.title = `${route.title} · LEADFORGE AI`;
  }, [route.title]);

  async function loadDemo() {
    if (seeding) return;
    setSeeding(true);
    try {
      const result = await api.seedDemo();
      const fresh = result.scenarios.filter((scenario) => !scenario.duplicate_webhook).length;
      if (fresh > 0) {
        toast.success(`Loaded ${result.scenarios.length} synthetic demo scenarios. All are labelled SYNTHETIC.`);
      } else {
        toast.info("Demo data is already loaded. Repeated seed is idempotent; nothing was duplicated.");
      }
      window.dispatchEvent(new Event("leadforge:refresh"));
      config.reload();
    } catch (error) {
      toast.error(friendlyError(error));
    } finally {
      setSeeding(false);
    }
  }

  const mode = config.data?.active_mode || "unknown";
  const isLive = mode === "live";

  return (
    <div className="min-h-screen">
      {/* Mobile sidebar backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/70 backdrop-blur-sm lg:hidden"
          onClick={() => setSidebarOpen(false)}
          role="presentation"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-[258px] flex-col border-r border-white/[0.07] bg-ink-900/95 backdrop-blur-2xl transition-transform duration-200 lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        }`}
        aria-label="Main navigation"
      >
        <div className="flex items-center justify-between px-5 py-5">
          <NavLink to="/" aria-label="LEADFORGE AI Overview" className="rounded-xl">
            <BrandLogo />
          </NavLink>
          <button
            type="button"
            className="btn-ghost p-1.5 lg:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="px-4">
          <div className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-[11px] font-medium ${
            isLive
              ? "border-emerald-400/25 bg-emerald-500/[0.07] text-emerald-100"
              : "border-amber-400/25 bg-amber-500/[0.07] text-amber-100"
          }`}>
            <span className={`h-1.5 w-1.5 rounded-full ${isLive ? "bg-emerald-400" : "bg-amber-400"}`} aria-hidden="true" />
            <span className="min-w-0 flex-1 truncate">
              {config.loading ? "Checking engine…" : isLive ? "Live LLM configured" : "Deterministic fallback"}
            </span>
          </div>
        </div>

        <nav className="mt-5 flex-1 overflow-y-auto px-3 pb-4">
          <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">Workspace</p>
          <ul className="space-y-1">
            {NAV_ITEMS.slice(0, 5).map((item) => (
              <SidebarLink key={item.to} item={item} />
            ))}
          </ul>
          <p className="mt-6 px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">Intelligence</p>
          <ul className="space-y-1">
            {NAV_ITEMS.slice(5, 8).map((item) => (
              <SidebarLink key={item.to} item={item} />
            ))}
          </ul>
          <p className="mt-6 px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">Platform</p>
          <ul className="space-y-1">
            {NAV_ITEMS.slice(8).map((item) => (
              <SidebarLink key={item.to} item={item} />
            ))}
          </ul>
        </nav>

        <div className="border-t border-white/[0.07] px-4 py-4">
          <div className="rounded-xl border border-white/[0.07] bg-white/[0.025] p-3">
            <p className="text-[11px] font-semibold text-slate-200">Simulation-safe by design</p>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
              Outbound messages are stored locally and labelled{" "}
              <span className="mono text-cyan-300">[SIMULATED]</span>. No real customer is contacted.
            </p>
          </div>
          <p className="mt-3 px-1 text-[10px] tracking-wide text-slate-600">Prewise Digital · AI Engineer assessment</p>
        </div>
      </aside>

      <div className="flex min-h-screen flex-col lg:pl-[258px]">
        <header className="sticky top-0 z-30 border-b border-white/[0.06] bg-ink-950/75 backdrop-blur-xl">
          <div className="flex items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                className="btn-secondary p-2 lg:hidden"
                onClick={() => setSidebarOpen(true)}
                aria-label="Open navigation"
              >
                <Menu className="h-4 w-4" aria-hidden="true" />
              </button>
              <div className="min-w-0">
                <p className="truncate text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-500">{route.crumb}</p>
                <h1 className="truncate text-base font-semibold text-white">{route.title}</h1>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <NavLink to="/settings" className="hidden items-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2 text-xs text-slate-300 transition hover:border-violet-400/40 hover:text-white sm:flex">
                <span className={`h-1.5 w-1.5 rounded-full ${isLive ? "bg-emerald-400" : "bg-amber-400"}`} aria-hidden="true" />
                <span className="max-w-[180px] truncate">
                  {config.loading ? "Engine…" : titleCase(mode.replace("_fallback", "") || "unknown")}
                  {config.data?.llm_model ? ` · ${config.data.llm_model}` : ""}
                </span>
              </NavLink>
              <button type="button" className="btn-primary px-3 py-2 text-xs sm:text-sm" onClick={loadDemo} disabled={seeding}>
                {seeding ? <RefreshCw className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Database className="h-4 w-4" aria-hidden="true" />}
                <span className="hidden sm:inline">{seeding ? "Loading demo…" : "Load demo data"}</span>
                <span className="sm:hidden">{seeding ? "Loading…" : "Demo data"}</span>
              </button>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1480px] flex-1 px-4 py-6 pb-28 sm:px-6 lg:px-8">
          <Outlet />
        </main>

        <footer className="border-t border-white/[0.05] px-4 py-4 text-center text-[11px] text-slate-600 sm:px-6 lg:px-8">
          LEADFORGE AI · deterministic guardrails, explainable scoring, simulated delivery.{" "}
          <NavLink to="/evaluation" className="text-slate-400 underline-offset-2 hover:text-violet-300 hover:underline">
            Evaluation Lab
          </NavLink>{" "}
          records real harness runs.
        </footer>
      </div>

      <ForgeAssistant />
    </div>
  );
}

function SidebarLink({ item }: { item: NavItem }) {
  const Icon = item.icon;
  return (
    <li>
      <NavLink
        to={item.to}
        end={item.end}
        className={({ isActive }) =>
          `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
            isActive
              ? "border border-violet-400/25 bg-gradient-to-r from-violet-500/20 via-violet-500/10 to-transparent text-white shadow-[inset_2px_0_0_0_#a855f7]"
              : "border border-transparent text-slate-400 hover:bg-white/[0.045] hover:text-slate-100"
          }`
        }
      >
        {({ isActive }) => (
          <>
            <Icon className={`h-[18px] w-[18px] shrink-0 ${isActive ? "text-violet-300" : "text-slate-500 group-hover:text-slate-300"}`} aria-hidden="true" />
            <span className="truncate">{item.label}</span>
          </>
        )}
      </NavLink>
    </li>
  );
}
