import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  BookOpen,
  CheckCircle2,
  Cpu,
  ExternalLink,
  Gauge,
  KeyRound,
  RefreshCw,
  Save,
  Settings,
  ShieldCheck,
  Trash2,
  Wifi,
} from "lucide-react";
import { api, getAdminKey, setAdminKey } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useToast } from "../components/Toast";
import {
  ActionButton,
  ErrorPanel,
  FallbackBanner,
  KeyValue,
  LoadingPanel,
  PageHeader,
  Panel,
} from "../components/ui";
import { formatDateTime, friendlyError, titleCase } from "../utils/format";

export function SettingsPage() {
  const toast = useToast();
  const configQuery = useApi((signal) => api.config(signal), []);
  const healthQuery = useApi((signal) => api.health(signal), []);
  const [adminKey, setAdminKeyState] = useState(getAdminKey());
  const [savedKeyHint, setSavedKeyHint] = useState(Boolean(getAdminKey()));
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    setAdminKeyState(getAdminKey());
    setSavedKeyHint(Boolean(getAdminKey()));
  }, []);

  const config = configQuery.data;
  const health = healthQuery.data;

  function saveKey(event: React.FormEvent) {
    event.preventDefault();
    setAdminKey(adminKey);
    setSavedKeyHint(Boolean(adminKey.trim()));
    toast.success(
      adminKey.trim()
        ? "Admin key stored for this browser tab session. It is sent only as the X-Admin-Key header."
        : "Stored admin key cleared.",
    );
    configQuery.reload();
    healthQuery.reload();
  }

  function clearKey() {
    setAdminKey("");
    setAdminKeyState("");
    setSavedKeyHint(false);
    toast.info("Stored admin key cleared from this tab session.");
    configQuery.reload();
    healthQuery.reload();
  }

  async function testConnection() {
    setTesting(true);
    try {
      const result = await api.health();
      toast.success(`Backend reachable: platform status ${result.status}, LLM mode ${result.llm.mode}.`);
      configQuery.reload();
      healthQuery.reload();
    } catch (error) {
      toast.error(friendlyError(error));
    } finally {
      setTesting(false);
    }
  }

  const docsBase = typeof window !== "undefined" ? `http://${window.location.hostname || "127.0.0.1"}:8000` : "http://127.0.0.1:8000";

  return (
    <div className="space-y-6 animate-fade-up">
      <PageHeader
        icon={Settings}
        title="Settings"
        subtitle="Read-only runtime configuration reported by the backend, plus browser-session admin key handling. Configuration is environment-driven by design; secrets never reach the browser."
        actions={
          <ActionButton onClick={() => { configQuery.reload(); healthQuery.reload(); }} loading={configQuery.loading || healthQuery.loading}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Reload configuration
          </ActionButton>
        }
      />

      {configQuery.error && !config ? (
        <ErrorPanel message={configQuery.error.message} onRetry={configQuery.reload} />
      ) : configQuery.loading && !config ? (
        <div className="glass-panel p-5"><LoadingPanel rows={7} /></div>
      ) : config ? (
        <>
          <FallbackBanner mode={config.active_mode} label={config.live_llm_configured ? "Live provider configured." : undefined} />

          <div className="grid gap-5 xl:grid-cols-12">
            <Panel className="xl:col-span-4" title="Admin API key" subtitle="Optional server-side protection for private routes. Webhooks stay public." icon={KeyRound}>
              <form onSubmit={saveKey} className="space-y-3">
                <div>
                  <label className="field-label" htmlFor="admin-key">X-Admin-Key value</label>
                  <input
                    id="admin-key"
                    type="password"
                    className="input"
                    value={adminKey}
                    onChange={(event) => setAdminKeyState(event.target.value)}
                    placeholder={savedKeyHint ? "A key is stored for this tab session" : "Enter the ADMIN_API_KEY value"}
                    autoComplete="off"
                    spellCheck={false}
                  />
                  <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">
                    Stored in <span className="mono text-slate-400">sessionStorage</span> only, cleared when the tab closes, and sent as the{" "}
                    <span className="mono text-slate-400">X-Admin-Key</span> header. It is never placed in URLs, logs or analytics.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <ActionButton type="submit" variant="primary">
                    <Save className="h-4 w-4" aria-hidden="true" /> Save key for this tab
                  </ActionButton>
                  <ActionButton type="button" variant="secondary" onClick={clearKey} disabled={!adminKey && !savedKeyHint}>
                    <Trash2 className="h-4 w-4" aria-hidden="true" /> Clear key
                  </ActionButton>
                </div>
              </form>
              <div className="mt-4 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-xs leading-relaxed text-slate-400">
                <p className="flex items-center gap-2 font-medium text-slate-200">
                  <ShieldCheck className="h-4 w-4 text-violet-300" aria-hidden="true" /> Server currently requires an admin key:{" "}
                  <span className={config.admin_key_required ? "text-amber-200" : "text-emerald-300"}>{config.admin_key_required ? "Yes" : "No"}</span>
                </p>
                <p className="mt-1.5">
                  When required, every private endpoint (leads, dashboard, reviews, workflows, evaluation, assistant, system, demo) returns 401 without the correct header. Website and Instagram webhooks remain public.
                </p>
              </div>
              <div className="mt-3 flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.02] px-3 py-2.5 text-xs">
                <span className="text-slate-400">Backend connectivity</span>
                <ActionButton type="button" variant="secondary" className="px-2.5 py-1.5 text-xs" onClick={testConnection} loading={testing}>
                  <Wifi className="h-3.5 w-3.5" aria-hidden="true" /> Test connection
                </ActionButton>
              </div>
              {health && (
                <p className="mt-2 text-[11px] text-slate-500">
                  Backend status: <span className="text-slate-300">{health.status}</span> · checked just now via the health endpoint.
                </p>
              )}
            </Panel>

            <Panel className="xl:col-span-4" title="AI engine" subtitle="Model provider settings are read from backend environment variables." icon={Cpu}>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3.5">
                <KeyValue label="Active mode">{titleCase(config.active_mode.replace(/_/g, " "))}</KeyValue>
                <KeyValue label="Live LLM configured">{config.live_llm_configured ? "Yes" : "No"}</KeyValue>
                <KeyValue label="Provider">{titleCase(config.llm_provider)}</KeyValue>
                <KeyValue label="Model" mono>{config.llm_model}</KeyValue>
                <KeyValue label="Base URL" mono>{config.llm_base_url}</KeyValue>
                <KeyValue label="Prompt version">{config.prompt_version}</KeyValue>
                <KeyValue label="Pricing configured">{config.pricing_configured ? "Yes" : "No"}</KeyValue>
                <KeyValue label="Langfuse observability">{config.langfuse_configured ? "Configured" : "Not configured"}</KeyValue>
                <KeyValue label="App environment">{titleCase(config.app_env)}</KeyValue>
                <KeyValue label="Database backend">{titleCase(config.database_backend)}</KeyValue>
              </dl>
              <div className="mt-4 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-xs leading-relaxed text-slate-400">
                Current mode: <span className="font-medium text-slate-200">{config.active_mode === "live" ? "Live OpenAI-compatible provider" : "Deterministic rule-based fallback (not an LLM)"}</span>.
                To change AI mode, set <span className="mono text-slate-300">LLM_PROVIDER</span>, <span className="mono text-slate-300">LLM_API_KEY</span>,{" "}
                <span className="mono text-slate-300">LLM_BASE_URL</span> and <span className="mono text-slate-300">LLM_MODEL</span> in the backend environment (or repo-root <span className="mono">.env</span>) and restart FastAPI.
                Never put secrets in frontend variables.
              </div>
              <p className="mt-2.5 text-[11px] text-slate-500">API keys are read only by the backend. The browser never receives them; live assistant calls are proxied through <span className="mono">/api/v1/assistant/chat</span>.</p>
            </Panel>

            <Panel className="xl:col-span-4" title="Scoring, guardrails & limits" subtitle="Runtime parameters enforced by deterministic Python code." icon={Gauge}>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3.5">
                <KeyValue label="Low-confidence threshold">{config.low_confidence_threshold}</KeyValue>
                <KeyValue label="Minimum budget (INR)">{config.min_budget_inr}</KeyValue>
                <KeyValue label="Auto-send follow-ups">{config.auto_send_followups ? "Enabled" : "Disabled (approval mode)"}</KeyValue>
                <KeyValue label="Max automated messages / lead">{config.max_automated_messages}</KeyValue>
                <KeyValue label="Max error retries">{config.max_error_retries}</KeyValue>
                <KeyValue label="Admin key required">{config.admin_key_required ? "Yes" : "No"}</KeyValue>
                <div className="col-span-2">
                  <KeyValue label="Booking URL (consultation invitation)"><span className="mono break-all text-xs">{config.booking_url || "Not configured — templates ask the customer to reply with a time"}</span></KeyValue>
                </div>
              </dl>
              <div className="mt-4 space-y-2 text-xs leading-relaxed text-slate-400">
                <p><span className="font-medium text-slate-200">Rubric:</span> need 20 · budget 25 · timeline 20 · authority 15 · intent 20. HOT 70–100, WARM 40–69, COLD 0–39. Unknown budget or authority earns zero.</p>
                <p><span className="font-medium text-slate-200">Routing precedence:</span> opt-out → sensitive → prompt injection → low confidence → classification. LLM output never changes statuses directly.</p>
                <p><span className="font-medium text-slate-200">Delivery:</span> simulated local outbox by default. A pluggable adapter interface exists for a future email or WhatsApp sandbox.</p>
              </div>
            </Panel>
          </div>

          <Panel title="How to change configuration" subtitle="The backend reads environment variables at startup; settings are intentionally not editable from the browser." icon={BookOpen}>
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">Environment variables (backend only)</h3>
                <pre className="mt-2 overflow-auto rounded-xl border border-white/[0.06] bg-black/30 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
{`DATABASE_URL=sqlite:///./leadforge.db
LLM_PROVIDER=auto
LLM_API_KEY=
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
LLM_TIMEOUT_SECONDS=30
LLM_MAX_RETRIES=2
PROMPT_VERSION=v2
AUTO_SEND_FOLLOWUPS=true
MAX_AUTOMATED_MESSAGES=3
MAX_ERROR_RETRIES=3
LOW_CONFIDENCE_THRESHOLD=0.58
ADMIN_API_KEY=
BOOKING_URL=https://meet.example.com/leadforge-consultation`}
                </pre>
                <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
                  Copy <span className="mono">.env.example</span> to <span className="mono">.env</span>, edit values, then restart the backend. For Supabase/Postgres set{" "}
                  <span className="mono">DATABASE_URL=postgresql+psycopg://…</span> and run <span className="mono">alembic upgrade head</span>.
                </p>
              </div>
              <div>
                <h3 className="text-sm font-semibold text-slate-100">Documentation & API reference</h3>
                <ul className="mt-2 space-y-2 text-sm">
                  {[
                    ["README.md", "Run commands, architecture, assumptions and limitations"],
                    ["docs/PRD.md", "Product requirements, success metrics, risks"],
                    ["docs/SCORING_RUBRIC.md", "One-page scoring, confidence and escalation rubric"],
                    ["docs/WORKFLOW.md", "Mermaid architecture and stage/retry diagram"],
                    ["docs/FAILURE_ANALYSIS.md", "Generated from actual evaluation runs"],
                    ["docs/REFLECTION.md", "Cost, latency, reliability and model-dependency reflection"],
                  ].map(([file, description]) => (
                    <li key={file} className="flex items-start gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2">
                      <BookOpen className="mt-0.5 h-4 w-4 shrink-0 text-violet-300" aria-hidden="true" />
                      <div>
                        <p className="mono text-xs text-slate-200">{file}</p>
                        <p className="mt-0.5 text-[11px] text-slate-500">{description}</p>
                      </div>
                    </li>
                  ))}
                </ul>
                <div className="mt-3 flex flex-wrap gap-2">
                  <a href={`${docsBase}/docs`} target="_blank" rel="noreferrer" className="btn-secondary text-xs">
                    Open FastAPI Swagger docs <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  </a>
                  <a href={`${docsBase}/openapi.json`} target="_blank" rel="noreferrer" className="btn-ghost text-xs">
                    OpenAPI JSON <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  </a>
                  <Link to="/evaluation" className="btn-ghost text-xs">
                    Open Evaluation Lab
                  </Link>
                </div>
                <p className="mt-2 text-[11px] text-slate-500">Swagger links assume the backend runs on port 8000 at this host.</p>
              </div>
            </div>
          </Panel>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" aria-hidden="true" />
              Configuration snapshot is non-secret. Values are fetched live, not hardcoded.
            </span>
            <span>Current time {formatDateTime(new Date().toISOString())}</span>
          </div>
        </>
      ) : null}
    </div>
  );
}
