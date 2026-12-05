/**
 * Answer card for one /api/ask response (UI_HANDOFF.md section 5).
 * - body as Markdown with line breaks kept; citation markers like [3, 5] are shown exactly as written
 *   (they are NOT indexes into `sources`, so nothing links them to the source list)
 * - type-specific notice, confidence badge, language tag, response time, copy of the full `answer`
 * - sources list, collapsible "searched pages" (`retrieved`), technical details (timings, model)
 */
import { useEffect, useId, useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertTriangle, Ban, Check, ChevronDown, Copy, FileStack, FileText,
  Gauge, HelpCircle, Info, Languages, MessageSquareText, SearchX,
} from "lucide-react";
import { BrandGlyph } from "@/components/brand/BrandMark";
import type { AskResponse } from "@/api/client";
import { cn } from "@/lib/utils";
import { ResponseActivity } from "./ResponseActivity";

const TYPE_INFO: Record<string, { label: string; note?: string; icon: typeof Info; tone: string }> = {
  answer: { label: "Answer", icon: MessageSquareText, tone: "answer" },
  no_answer: {
    label: "Not found",
    note: "Not found in the SFS documents.",
    icon: SearchX,
    tone: "neutral",
  },
  clarify: {
    label: "Clarification needed",
    note: "The assistant needs more detail to answer. Reply below.",
    icon: HelpCircle,
    tone: "clarify",
  },
  not_documented: {
    label: "Not documented",
    note: "This is not part of the SFS technical documentation.",
    icon: Info,
    tone: "info",
  },
  out_of_scope: {
    label: "Out of scope",
    note: "This is outside the scope of the SFS product documentation.",
    icon: Ban,
    tone: "info",
  },
};

const CONF_LABEL: Record<string, string> = { high: "High confidence", medium: "Medium confidence", low: "Low confidence" };

function CopyButton({ text, source = false }: { text: string; source?: boolean }) {
  const [feedback, setFeedback] = useState<{ ok: boolean } | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const tipId = useId();
  const label = source ? "Copy source reference" : "Copy answer";
  const message = feedback ? (feedback.ok ? "Copied" : "Copy failed") : label;
  const Icon = !feedback ? Copy : feedback.ok ? Check : AlertTriangle;
  useEffect(() => {
    if (!feedback) return;
    const id = window.setTimeout(() => setFeedback(null), 1800);
    return () => window.clearTimeout(id);
  }, [feedback]);

  async function copy() {
    setDismissed(false);
    try {
      await navigator.clipboard.writeText(text);
      setFeedback({ ok: true });
    } catch {
      setFeedback({ ok: false });
    }
  }

  return (
    <button
      type="button"
      className={cn("nb-icon-btn nb-copy", source && "nb-copy--source")}
      aria-label={label}
      aria-describedby={tipId}
      data-feedback={feedback ? (feedback.ok ? "ok" : "fail") : undefined}
      data-dismissed={dismissed}
      onClick={copy}
      onPointerEnter={() => setDismissed(false)}
      onFocus={() => setDismissed(false)}
      onKeyDown={(e) => { if (e.key === "Escape") setDismissed(true); }}
    >
      <Icon key={message} aria-hidden="true" />
      {!source && <span>{message}</span>}
      <span id={tipId} role="tooltip" className="nb-copy-tip">
        {feedback ? message : source ? "Copy citation, file and page when available" : "Copy full answer with sources"}
      </span>
      <span className="sr-only" role="status">{feedback ? message : ""}</span>
    </button>
  );
}

const markdownComponents: Components = {
  table({ children }) {
    return (
      <div className="nb-table-scroll" tabIndex={0} role="region" aria-label="Answer table">
        <table>{children}</table>
      </div>
    );
  },
};

const VISIBLE_SOURCES = 3;

function SourceCards({ sources }: { sources: AskResponse["sources"] }) {
  return (
    <ul className="nb-source-cards">
      {sources.map((source, index) => (
        <li key={`${source.citation}-${index}`}>
          <div className="nb-source-heading">
            <strong className="nb-source-title">{source.citation}</strong>
            <CopyButton source text={`${source.citation}\n${source.file}${source.page !== null ? ` · page ${source.page}` : ""}`} />
          </div>
          <div className="nb-source-locator">
            <FileText aria-hidden="true" />
            <span className="nb-source-file">{source.file}</span>
            {source.page !== null && <span className="nb-source-page">Page {source.page}</span>}
          </div>
        </li>
      ))}
    </ul>
  );
}

interface AnswerCardProps {
  response: AskResponse;
  /** The question as submitted, when displayed as a standalone answer. */
  question?: string;
  /** Browser-measured round trip, if known. */
  clientMs?: number;
  warnings?: string[];
  compact?: boolean;
}

export function AnswerCard({ response: r, question, clientMs, warnings = [], compact }: AnswerCardProps) {
  const questionText = question ?? r.question;
  const info = TYPE_INFO[r.type] ?? { label: r.type, icon: Info, tone: "neutral" };
  const Icon = info.icon;
  const moreSources = r.sources.length - VISIBLE_SOURCES;

  return (
    <article className={cn("nb-answer-card", compact && "is-compact")} data-testid="result" data-type={r.type}>
      {!compact && (
        <header className="nb-answer-head">
          <div className="nb-answer-byline">
            <span className="nb-assistant-icon" aria-hidden="true"><BrandGlyph /></span>
            <strong>SFS Assistant</strong>
            <CopyButton key={r.answer} text={r.answer} />
          </div>
          <h1 className={cn("nb-answer-question", questionText.length > 96 && "is-long")}>{questionText}</h1>
        </header>
      )}

      <section className="nb-sources" aria-label="Sources">
        <h2 className="nb-answer-label">
          <FileStack aria-hidden="true" /> Sources <span className="nb-source-count">{r.sources.length}</span>
        </h2>
        {r.sources.length === 0 ? (
          <p className="nb-muted">No sources cited for this answer.</p>
        ) : (
          <SourceCards sources={r.sources.slice(0, VISIBLE_SOURCES)} />
        )}
        {moreSources > 0 && (
          <details className="nb-more-sources">
            <summary><ChevronDown aria-hidden="true" /> {moreSources} more {moreSources === 1 ? "source" : "sources"}</summary>
            <SourceCards sources={r.sources.slice(VISIBLE_SOURCES)} />
          </details>
        )}
      </section>

      <section className="nb-answer-reading" aria-label={info.label}>
        <div className="nb-answer-section-head">
          <h2 className="nb-answer-label"><Icon aria-hidden="true" /> {info.label}</h2>
          <span className={cn("nb-badge", `nb-conf--${r.confidence}`)} title="Confidence reported by the backend">
            <Gauge aria-hidden="true" /> {CONF_LABEL[r.confidence] ?? r.confidence}
          </span>
        </div>
        {info.note && (
          <p className={cn("nb-type-note", `nb-type-note--${info.tone}`)}>{info.note}</p>
        )}
        <div className="nb-md" lang={r.language.toLowerCase()}>
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>{r.body}</ReactMarkdown>
        </div>
        {r.unsupported_numbers.length > 0 && (
          <aside className="nb-warn" data-testid="unsupported" aria-label="Numerical warning">
            <AlertTriangle aria-hidden="true" />
            <div>
              <strong>Check these numbers against the source documents</strong>
              <p>Numbers not found in the cited sources: {r.unsupported_numbers.join(", ")}</p>
            </div>
          </aside>
        )}
      </section>

      <footer className="nb-answer-footer">
        <div className="nb-answer-meta">
          <span><Languages aria-hidden="true" /> Language <strong>{r.language}</strong></span>
          {compact && <CopyButton key={r.answer} text={r.answer} />}
        </div>

        {r.retrieved.length > 0 && (
          <details className="nb-details">
            <summary>
              <FileStack aria-hidden="true" /> Searched pages ({r.retrieved.length}) <ChevronDown aria-hidden="true" />
            </summary>
            <ul className="nb-searched-pages">
              {r.retrieved.map((citation, i) => <li key={`${citation}-${i}`}>{citation}</li>)}
            </ul>
          </details>
        )}
        <ResponseActivity response={r} clientMs={clientMs} warnings={warnings} />
      </footer>
    </article>
  );
}
