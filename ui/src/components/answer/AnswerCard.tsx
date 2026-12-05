/**
 * Answer card for one /api/ask response (UI_HANDOFF.md section 5).
 * - body as Markdown with line breaks kept; citation markers like [3, 5] are shown exactly as written
 *   (they are NOT indexes into `sources`, so nothing links them to the source list)
 * - type-specific notice, confidence badge, language tag, response time, copy of the full `answer`
 * - sources list, collapsible "searched pages" (`retrieved`), technical details (timings, model)
 */
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AlertTriangle, Ban, Check, ChevronDown, Copy, FileText, HelpCircle, Info, SearchX } from "lucide-react";
import { BrandGlyph } from "@/components/brand/BrandMark";
import type { AskResponse } from "@/api/client";
import { cn } from "@/lib/utils";

const TYPE_INFO: Record<string, { label: string; note?: string; icon: typeof Info; tone: string }> = {
  answer: { label: "Answer", icon: FileText, tone: "answer" },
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

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "ok" | "fail">("idle");
  return (
    <button
      type="button"
      className="nb-icon-btn"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setState("ok");
        } catch {
          setState("fail");
        }
        setTimeout(() => setState("idle"), 1800);
      }}
      title="Copy the full answer with sources and confidence"
      aria-label="Copy answer"
    >
      {state === "ok" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
      <span>{state === "ok" ? "Copied" : state === "fail" ? "Copy failed" : "Copy answer"}</span>
    </button>
  );
}

interface AnswerCardProps {
  response: AskResponse;
  /** Browser-measured round trip, if known. */
  clientMs?: number;
  warnings?: string[];
  compact?: boolean;
}

export function AnswerCard({ response: r, clientMs, warnings = [], compact }: AnswerCardProps) {
  const info = TYPE_INFO[r.type] ?? { label: r.type, icon: Info, tone: "neutral" };
  const Icon = info.icon;
  const total = Number.isFinite(r.timings_s.total) ? r.timings_s.total : null;
  const stages = Object.entries(r.timings_s).filter(([k, v]) => k !== "total" && typeof v === "number");

  return (
    <article className={cn("nb-answer-card", compact && "is-compact")} data-testid="result" data-type={r.type}>
      {!compact && (
        <header className="nb-answer-head">
          <span className="nb-assistant-icon" aria-hidden="true">
            <BrandGlyph />
          </span>
          <strong>SFS Assistant</strong>
          <span className={cn("nb-badge", `nb-badge--${info.tone}`)}>
            <Icon aria-hidden="true" /> {info.label}
          </span>
          <span className={cn("nb-badge", `nb-conf--${r.confidence}`)} title="Computed by the backend's rules">
            {CONF_LABEL[r.confidence] ?? r.confidence}
          </span>
          <span className="nb-badge nb-badge--lang" title="Answer language">
            {r.language}
          </span>
          {total !== null && <span className="nb-answer-time">{total.toFixed(1)} s</span>}
          <span className="nb-answer-head-spacer" />
          <CopyButton text={r.answer} />
        </header>
      )}

      {info.note && (
        <p className={cn("nb-type-note", `nb-type-note--${info.tone}`)}>
          <Icon aria-hidden="true" /> {info.note}
        </p>
      )}

      <div className="nb-md">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{r.body}</ReactMarkdown>
      </div>

      {r.unsupported_numbers.length > 0 && (
        <p className="nb-warn" data-testid="unsupported">
          <AlertTriangle aria-hidden="true" />
          <span>
            Numbers not found in the cited sources: <strong>{r.unsupported_numbers.join(", ")}</strong>. Check them in
            the documents.
          </span>
        </p>
      )}

      <section className="nb-sources" aria-label="Sources">
        <h3>
          Sources <span>{r.sources.length}</span>
        </h3>
        {r.sources.length === 0 ? (
          <p className="nb-muted">No sources cited for this answer.</p>
        ) : (
          <ul>
            {r.sources.map((s, i) => (
              <li key={`${s.citation}-${i}`}>
                <FileText aria-hidden="true" />
                <div>
                  <div className="nb-source-title">{s.citation}</div>
                  <div className="nb-source-file" title={s.file}>
                    {s.file}
                    {s.page !== null ? ` · page ${s.page}` : ""}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {r.retrieved.length > 0 && (
        <details className="nb-details">
          <summary>
            <ChevronDown aria-hidden="true" /> Searched pages ({r.retrieved.length})
          </summary>
          <ol>
            {r.retrieved.map((c, i) => (
              <li key={`${c}-${i}`}>{c}</li>
            ))}
          </ol>
        </details>
      )}

      <details className="nb-details nb-details--tech">
        <summary>
          <ChevronDown aria-hidden="true" /> Technical details
        </summary>
        <dl>
          <dt>Server time</dt>
          <dd>
            {total !== null ? `${total.toFixed(2)} s` : "not reported"}
            {stages.length > 0 && ` (${stages.map(([k, v]) => `${k} ${(v as number).toFixed(2)} s`).join(", ")})`}
          </dd>
          {clientMs !== undefined && (
            <>
              <dt>Browser round trip</dt>
              <dd>{(clientMs / 1000).toFixed(2)} s</dd>
            </>
          )}
          <dt>Model</dt>
          <dd>{r.model || "not reported"}</dd>
          <dt>Prompt version</dt>
          <dd>{r.prompt_version || "not reported"}</dd>
          {warnings.length > 0 && (
            <>
              <dt>Contract warnings</dt>
              <dd>{warnings.join("; ")}</dd>
            </>
          )}
        </dl>
      </details>
      {compact && (
        <div className="nb-answer-compact-actions">
          <CopyButton text={r.answer} />
        </div>
      )}
    </article>
  );
}
