import { useEffect, useMemo, useRef, useState } from "react";
import { Bot, Eraser, Send, Sparkles, X } from "lucide-react";
import { useLocation } from "react-router-dom";
import { api } from "../services/api";
import type { AssistantResponse } from "../types";
import { friendlyError } from "../utils/format";
import { InlineSpinner } from "./ui";

interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  text: string;
  mode?: string;
  notice?: string | null;
  sources?: string[];
}

const PAGE_SUGGESTIONS: Record<string, string[]> = {
  overview: [
    "What does the current pipeline mean?",
    "Which leads need attention first?",
    "Is live AI or fallback mode active?",
  ],
  lead_detail: [
    "Why was this lead classified this way?",
    "Explain the confidence score.",
    "What information is missing?",
  ],
  qualification: [
    "Which workflow stage failed or succeeded?",
    "Explain the extraction output.",
    "Why is no automated message sent?",
  ],
  conversations: [
    "Are these messages real or simulated?",
    "Which messages are waiting for approval?",
    "Why can an opted-out lead not be messaged?",
  ],
  human_review: [
    "Why was this lead escalated?",
    "What was the original AI decision?",
    "How do I correct a classification safely?",
  ],
  evaluation: [
    "Explain this confusion matrix.",
    "What does hot-lead recall mean?",
    "Is the V1 vs V2 comparison a live LLM result?",
  ],
  workflows: [
    "Why did the latest workflow fail?",
    "What do the workflow stages do?",
    "How does retry work?",
  ],
  system_health: [
    "Why did the qualification workflow fail?",
    "Is the backend and database healthy?",
    "Which errors are still open?",
  ],
  settings: [
    "Is live AI configured?",
    "What do the scoring limits mean?",
    "Where are secrets stored?",
  ],
};

function contextFromPath(pathname: string): { page: string; label: string; leadId: string | null } {
  const leadMatch = pathname.match(/^\/leads\/([^/]+)/);
  if (leadMatch) return { page: "lead_detail", label: "Lead detail", leadId: decodeURIComponent(leadMatch[1]) };
  if (pathname.startsWith("/leads")) return { page: "leads", label: "Lead Inbox", leadId: null };
  if (pathname.startsWith("/qualification")) return { page: "qualification", label: "AI Qualification", leadId: null };
  if (pathname.startsWith("/conversations")) return { page: "conversations", label: "Conversations", leadId: null };
  if (pathname.startsWith("/reviews")) return { page: "human_review", label: "Human Review", leadId: null };
  if (pathname.startsWith("/evaluation")) return { page: "evaluation", label: "Evaluation Lab", leadId: null };
  if (pathname.startsWith("/workflows")) return { page: "workflows", label: "Workflow Monitor", leadId: null };
  if (pathname.startsWith("/system")) return { page: "system_health", label: "System Health", leadId: null };
  if (pathname.startsWith("/settings")) return { page: "settings", label: "Settings", leadId: null };
  return { page: "overview", label: "Overview", leadId: null };
}

export function ForgeAssistant() {
  const location = useLocation();
  const context = useMemo(() => contextFromPath(location.pathname), [location.pathname]);
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const nextId = useRef(1);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const suggestions = PAGE_SUGGESTIONS[context.page] || PAGE_SUGGESTIONS.overview;

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 60);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.clearTimeout(timer);
    };
  }, [open]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, sending, open]);

  async function ask(question: string) {
    const trimmed = question.trim();
    if (!trimmed || sending) return;
    const userMessage: ChatMessage = { id: nextId.current++, role: "user", text: trimmed };
    setMessages((items) => [...items, userMessage]);
    setInput("");
    setSending(true);
    try {
      const response: AssistantResponse = await api.assistantChat({
        message: trimmed,
        page_context: context.page,
        lead_id: context.leadId,
      });
      setMessages((items) => [
        ...items,
        {
          id: nextId.current++,
          role: "assistant",
          text: response.answer,
          mode: response.mode,
          notice: response.notice,
          sources: response.sources,
        },
      ]);
    } catch (error) {
      setMessages((items) => [
        ...items,
        {
          id: nextId.current++,
          role: "assistant",
          text: `I could not get an answer: ${friendlyError(error)}`,
          mode: "error",
        },
      ]);
    } finally {
      setSending(false);
    }
  }

  function modeLabel(mode?: string) {
    if (mode === "live") return "Live LLM";
    if (mode === "local_help_fallback") return "Local help (LLM fallback)";
    if (mode === "local_help") return "Local help mode";
    if (mode === "error") return "Error";
    return "";
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="fixed bottom-5 right-5 z-[70] flex items-center gap-2 rounded-full border border-violet-300/30 bg-gradient-to-r from-forge-violet via-forge-purple to-forge-violet px-4 py-3 text-sm font-semibold text-white shadow-glow transition hover:brightness-110"
        aria-label={open ? "Close Forge Assistant" : "Open Forge Assistant"}
        aria-expanded={open}
      >
        {open ? <X className="h-4 w-4" aria-hidden="true" /> : <Bot className="h-4 w-4" aria-hidden="true" />}
        <span className="hidden sm:inline">FORGE ASSISTANT</span>
        <span className="sm:hidden">FORGE</span>
        <Sparkles className="h-3.5 w-3.5 opacity-80" aria-hidden="true" />
      </button>

      {open && (
        <aside
          role="dialog"
          aria-label="Forge Assistant contextual help"
          className="fixed bottom-20 right-3 z-[65] flex h-[min(620px,calc(100vh-7rem))] w-[min(410px,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-2xl border border-white/10 bg-ink-900/95 shadow-panel backdrop-blur-2xl animate-fade-up sm:right-5"
        >
          <header className="flex items-start justify-between gap-3 border-b border-white/[0.07] bg-gradient-to-r from-violet-500/10 via-transparent to-cyan-500/5 px-4 py-3.5">
            <div className="flex items-start gap-2.5">
              <span className="mt-0.5 flex h-8 w-8 items-center justify-center rounded-xl bg-violet-500/20 text-violet-200">
                <Bot className="h-4 w-4" aria-hidden="true" />
              </span>
              <div>
                <h2 className="text-sm font-semibold tracking-wide text-white">FORGE ASSISTANT</h2>
                <p className="mt-0.5 text-[11px] text-slate-400">
                  Context: <span className="text-slate-200">{context.label}</span>
                  {context.leadId ? ` · lead ${context.leadId.slice(0, 8)}` : ""}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                className="btn-ghost p-1.5"
                onClick={() => setMessages([])}
                aria-label="Clear conversation"
                title="Clear conversation"
                disabled={messages.length === 0}
              >
                <Eraser className="h-4 w-4" aria-hidden="true" />
              </button>
              <button type="button" className="btn-ghost p-1.5" onClick={() => setOpen(false)} aria-label="Close assistant">
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </header>

          <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
            {messages.length === 0 && (
              <div className="rounded-xl border border-white/[0.07] bg-white/[0.03] p-3.5">
                <p className="text-sm font-medium text-slate-200">Ask about this page.</p>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">
                  I answer from the selected page context and stored database records only. I never invent metrics,
                  leads or system status. If a live LLM is not configured, I run in clearly labelled local help mode.
                </p>
              </div>
            )}

            {messages.map((message) => (
              <div key={message.id} className={message.role === "user" ? "flex justify-end" : "flex justify-start"}>
                <div
                  className={
                    message.role === "user"
                      ? "max-w-[88%] rounded-2xl rounded-br-md bg-violet-500/25 px-3.5 py-2.5 text-sm text-violet-50"
                      : "max-w-[94%] rounded-2xl rounded-bl-md border border-white/[0.07] bg-white/[0.04] px-3.5 py-3"
                  }
                >
                  {message.role === "assistant" && message.mode && (
                    <div className="mb-1.5 flex flex-wrap items-center gap-2">
                      <span
                        className={`badge ${
                          message.mode === "live"
                            ? "border-emerald-400/35 bg-emerald-500/15 text-emerald-200"
                            : message.mode === "error"
                              ? "border-rose-400/35 bg-rose-500/15 text-rose-200"
                              : "border-amber-400/35 bg-amber-500/15 text-amber-100"
                        }`}
                      >
                        {modeLabel(message.mode)}
                      </span>
                    </div>
                  )}
                  <div className="prose-answer">{message.text}</div>
                  {message.notice && (
                    <p className="mt-2.5 border-t border-white/[0.07] pt-2 text-[11px] leading-relaxed text-amber-200/80">
                      {message.notice}
                    </p>
                  )}
                  {message.sources && message.sources.length > 0 && (
                    <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">Sources: {message.sources.join(" · ")}</p>
                  )}
                </div>
              </div>
            ))}
            {sending && (
              <div className="flex justify-start">
                <div className="rounded-2xl border border-white/[0.07] bg-white/[0.04] px-3.5 py-3">
                  <InlineSpinner label="Checking stored context…" />
                </div>
              </div>
            )}
          </div>

          <div className="border-t border-white/[0.07] px-4 pb-4 pt-3">
            <div className="no-scrollbar mb-2.5 flex gap-1.5 overflow-x-auto pb-0.5">
              {suggestions.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  onClick={() => ask(suggestion)}
                  disabled={sending}
                  className="shrink-0 rounded-full border border-white/10 bg-white/[0.03] px-2.5 py-1 text-[11px] text-slate-300 transition hover:border-violet-400/40 hover:text-white disabled:opacity-50"
                >
                  {suggestion}
                </button>
              ))}
            </div>
            <form
              className="flex items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                void ask(input);
              }}
            >
              <label className="sr-only" htmlFor="forge-assistant-input">
                Ask FORGE ASSISTANT
              </label>
              <textarea
                id="forge-assistant-input"
                ref={inputRef}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void ask(input);
                  }
                }}
                rows={2}
                maxLength={2000}
                placeholder="Ask about this page or selected record…"
                className="input max-h-28 min-h-[46px] resize-none py-2.5 text-sm"
              />
              <button type="submit" className="btn-primary h-[46px] px-3.5" disabled={sending || !input.trim()} aria-label="Send question">
                <Send className="h-4 w-4" aria-hidden="true" />
              </button>
            </form>
            <p className="mt-2 text-[10px] leading-relaxed text-slate-500">
              Grounded in authorised backend context. API keys never leave the server.
            </p>
          </div>
        </aside>
      )}
    </>
  );
}
