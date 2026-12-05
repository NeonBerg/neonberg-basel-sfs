/**
 * Batch questions: paste a list or upload a question file (.xlsx / .jsonl / .txt), preview it, then process
 * it one question at a time through POST /api/ask (useBatch). Results export to Excel and JSONL in the
 * pipeline batch runner's format. Question files are question lists, not knowledge-base documents.
 */
import { Fragment, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDashed,
  Download,
  FileSpreadsheet,
  ListPlus,
  Loader2,
  Play,
  RefreshCw,
  Square,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { parseAskResponse } from "@/api/parse";
import { AnswerCard } from "@/components/answer/AnswerCard";
import { downloadBlob, exportBaseName, toJsonl, toXlsx, type BatchRecord } from "@/batch/exports";
import { ACCEPTED_EXTENSIONS, parseTextQuestions, QuestionFileError, type ParsedQuestions } from "@/batch/questions";
import { counts, type BatchItem, type BatchRun } from "@/batch/useBatch";
import { cn } from "@/lib/utils";

export interface StagedFile {
  name: string;
  size: number;
  parsed?: ParsedQuestions;
  error?: string;
}

interface BatchViewProps {
  tab: "paste" | "upload";
  onTab: (t: "paste" | "upload") => void;
  pasteText: string;
  onPasteText: (t: string) => void;
  staged: StagedFile | null;
  onPickFile: () => void;
  onDropFile: (f: File) => void;
  onRemoveFile: () => void;
  run: BatchRun | null;
  active: boolean;
  /** Why processing cannot start right now (e.g. a single question is still being answered). */
  blockedReason: string | null;
  onStart: (items: ParsedQuestions["items"], source: string) => void;
  onStop: () => void;
  onClear: () => void;
}

const fmtSize = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`);
const PREVIEW = 8;

function StatusCell({ item }: { item: BatchItem }) {
  const map = {
    pending: { icon: CircleDashed, label: "Pending", cls: "is-pending" },
    running: { icon: Loader2, label: "Running", cls: "is-running" },
    done: { icon: CheckCircle2, label: "Done", cls: "is-done" },
    failed: { icon: XCircle, label: "Failed", cls: "is-failed" },
    skipped: { icon: Square, label: "Not sent", cls: "is-skipped" },
  } as const;
  const s = map[item.status];
  return (
    <span className={cn("nb-status", s.cls)}>
      <s.icon aria-hidden="true" className={item.status === "running" ? "animate-spin" : undefined} /> {s.label}
    </span>
  );
}

function ResultDetail({ item }: { item: BatchItem }) {
  if (item.status === "failed") return <p className="nb-batch-error">{item.error}</p>;
  if (!item.record) return null;
  try {
    const { response, warnings } = parseAskResponse(item.record);
    return <AnswerCard response={response} clientMs={item.record.response_time_s * 1000} warnings={warnings} compact />;
  } catch (e) {
    return <p className="nb-batch-error">Unreadable response: {e instanceof Error ? e.message : String(e)}</p>;
  }
}

export function BatchView(p: BatchViewProps) {
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const dropRef = useRef<HTMLDivElement>(null);
  const [dragOver, setDragOver] = useState(false);

  const pasted = useMemo(() => {
    if (!p.pasteText.trim()) return null;
    try {
      return parseTextQuestions(p.pasteText);
    } catch (e) {
      return e instanceof QuestionFileError ? null : null;
    }
  }, [p.pasteText]);

  const list = p.tab === "paste" ? pasted : (p.staged?.parsed ?? null);
  const source = p.tab === "paste" ? "pasted-questions" : (p.staged?.name ?? "questions");
  const run = p.run;
  const c = run ? counts(run.items) : null;
  const records = run?.items.flatMap((it) => (it.record ? [it.record] : [])) ?? [];
  const progress = c && c.total ? ((c.done + c.failed) / c.total) * 100 : 0;
  const canStart = !!list && list.items.length > 0 && !p.active && !p.blockedReason;

  const exportAs = (kind: "xlsx" | "jsonl") => {
    if (!run || !records.length) return;
    const base = exportBaseName(run.source);
    if (kind === "jsonl") downloadBlob(toJsonl(records as BatchRecord[]), `${base}.jsonl`, "application/x-ndjson");
    else
      downloadBlob(
        toXlsx(records as BatchRecord[]) as BlobPart,
        `${base}.xlsx`,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      );
  };

  return (
    <div className="nb-batch">
      <div className="nb-batch-inner">
        <div className="nb-batch-title">
          <div>
            <div className="nb-eyebrow">Question lists</div>
            <h1>Batch questions</h1>
            <p>
              Paste several questions or upload a question file. Each question is sent to the assistant one at a
              time, and every answer is kept with its ID, sources, confidence and response time.
            </p>
          </div>
        </div>

        <div className="nb-batch-grid">
          {/* 01: input */}
          <section className="nb-card" aria-labelledby="nb-b1">
            <h2 id="nb-b1">
              <ListPlus aria-hidden="true" /> 01 / Add questions
            </h2>
            <div className="nb-tabs" role="tablist" aria-label="How to add questions">
              <button
                type="button"
                role="tab"
                aria-selected={p.tab === "paste"}
                className={cn("nb-tab", p.tab === "paste" && "is-active")}
                onClick={() => p.onTab("paste")}
              >
                Paste questions
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={p.tab === "upload"}
                className={cn("nb-tab", p.tab === "upload" && "is-active")}
                onClick={() => p.onTab("upload")}
              >
                Upload file
              </button>
            </div>

            {p.tab === "paste" ? (
              <div className="nb-paste">
                <label htmlFor="nb-paste" className="sr-only">
                  Questions, one per line
                </label>
                <textarea
                  id="nb-paste"
                  value={p.pasteText}
                  onChange={(e) => p.onPasteText(e.target.value)}
                  placeholder={"One question per line. Blank lines are ignored.\nExample:\nFirst question\nSecond question"}
                  rows={8}
                />
                <p className="nb-muted" aria-live="polite">
                  {pasted ? `${pasted.items.length} question${pasted.items.length === 1 ? "" : "s"} detected` : "No questions yet"}
                </p>
              </div>
            ) : (
              <div className="nb-upload">
                {!p.staged ? (
                  <div
                    ref={dropRef}
                    className={cn("nb-dropzone", dragOver && "is-over")}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDragOver(true);
                    }}
                    onDragLeave={() => setDragOver(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragOver(false);
                      const f = e.dataTransfer.files?.[0];
                      if (f) p.onDropFile(f);
                    }}
                  >
                    <span className="nb-upload-symbol" aria-hidden="true">
                      <Upload />
                    </span>
                    <strong>Drop a question file here</strong>
                    <small>Excel (.xlsx), JSONL (.jsonl) or text (.txt)</small>
                    <button type="button" className="nb-btn" onClick={p.onPickFile}>
                      Choose file
                    </button>
                  </div>
                ) : (
                  <div className={cn("nb-file", p.staged.error && "has-error")}>
                    <FileSpreadsheet aria-hidden="true" />
                    <div className="nb-file-meta">
                      <strong title={p.staged.name}>{p.staged.name}</strong>
                      <span>
                        {fmtSize(p.staged.size)}
                        {p.staged.parsed &&
                          ` · ${p.staged.parsed.items.length} question${p.staged.parsed.items.length === 1 ? "" : "s"}`}
                      </span>
                    </div>
                    <button type="button" className="nb-btn nb-btn--ghost" onClick={p.onPickFile} disabled={p.active}>
                      <RefreshCw aria-hidden="true" /> Replace
                    </button>
                    <button type="button" className="nb-btn nb-btn--ghost" onClick={p.onRemoveFile} disabled={p.active}>
                      <Trash2 aria-hidden="true" /> Remove
                    </button>
                  </div>
                )}
                {p.staged?.error && (
                  <p className="nb-batch-error" role="alert">
                    <AlertTriangle aria-hidden="true" /> This file cannot be used: {p.staged.error}.
                  </p>
                )}
                <p className="nb-format-note">
                  Excel: a <b>Question</b> column and an optional <b>ID</b> column in the first row of the active
                  sheet. JSONL: one object per line with <b>Question</b> and optional <b>ID</b>. TXT: one question per
                  line. Accepted: {ACCEPTED_EXTENSIONS.join(", ")}.
                </p>
              </div>
            )}

            {list && (
              <div className="nb-preview">
                <div className="nb-preview-head">
                  <strong>Preview</strong>
                  <span>
                    {list.items.length} question{list.items.length === 1 ? "" : "s"}
                  </span>
                </div>
                {list.warnings.length > 0 && <p className="nb-muted">Note: {list.warnings.join("; ")}</p>}
                <ol>
                  {list.items.slice(0, PREVIEW).map((q, i) => (
                    <li key={`${q.id}-${i}`}>
                      <span className="nb-qid">{q.id}</span>
                      <span className="nb-qtext">{q.question}</span>
                    </li>
                  ))}
                </ol>
                {list.items.length > PREVIEW && <p className="nb-muted">…and {list.items.length - PREVIEW} more</p>}
              </div>
            )}

            <div className="nb-start-row">
              <button
                type="button"
                className="nb-send nb-send--wide"
                disabled={!canStart}
                onClick={() => list && p.onStart(list.items, source)}
              >
                <Play aria-hidden="true" />
                {list ? `Start processing ${list.items.length} question${list.items.length === 1 ? "" : "s"}` : "Start processing"}
              </button>
              {p.blockedReason && <span className="nb-muted">{p.blockedReason}</span>}
              {p.active && <span className="nb-muted">A batch is running.</span>}
            </div>
          </section>

          {/* 02: progress + exports */}
          <section className="nb-card" aria-labelledby="nb-b2">
            <h2 id="nb-b2">
              <FileSpreadsheet aria-hidden="true" /> 02 / Progress &amp; exports
            </h2>
            {!run ? (
              <p className="nb-muted">No batch run yet. Add questions and press Start processing.</p>
            ) : (
              <>
                <div className="nb-progress-head">
                  <span>
                    {run.state === "running" && "Processing one question at a time"}
                    {run.state === "stopping" && "Stopping after the current question"}
                    {run.state === "stopped" && "Stopped: remaining questions were not sent"}
                    {run.state === "finished" && "Finished"}
                  </span>
                  <strong>
                    {c!.done + c!.failed} of {c!.total}
                  </strong>
                </div>
                <div
                  className="nb-progress-track"
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={c!.total}
                  aria-valuenow={c!.done + c!.failed}
                  aria-label="Questions answered"
                >
                  <span style={{ width: `${progress}%` }} />
                </div>
                <div className="nb-metrics">
                  <div className="nb-metric">
                    <div className="nb-number">{c!.done}</div>
                    <p>Completed</p>
                  </div>
                  <div className="nb-metric">
                    <div className={cn("nb-number", c!.failed > 0 && "is-failed")}>{c!.failed}</div>
                    <p>Failed</p>
                  </div>
                  <div className="nb-metric">
                    <div className="nb-number">{c!.pending + c!.running}</div>
                    <p>Pending</p>
                  </div>
                  {c!.skipped > 0 && (
                    <div className="nb-metric">
                      <div className="nb-number">{c!.skipped}</div>
                      <p>Not sent</p>
                    </div>
                  )}
                </div>
                <div className="nb-exports">
                  {p.active ? (
                    <button type="button" className="nb-stop" onClick={p.onStop} disabled={run.state === "stopping"}>
                      <Square aria-hidden="true" /> {run.state === "stopping" ? "Stopping…" : "Stop after current question"}
                    </button>
                  ) : (
                    <button type="button" className="nb-btn nb-btn--ghost" onClick={p.onClear}>
                      <Trash2 aria-hidden="true" /> Clear results
                    </button>
                  )}
                  <button type="button" className="nb-btn" onClick={() => exportAs("xlsx")} disabled={!records.length}>
                    <Download aria-hidden="true" /> Excel
                  </button>
                  <button type="button" className="nb-btn" onClick={() => exportAs("jsonl")} disabled={!records.length}>
                    <Download aria-hidden="true" /> JSONL
                  </button>
                </div>
                <p className="nb-format-note">
                  Exports contain the questions answered so far, including failures, with the full answer text,
                  sources, confidence, type, response time and start time. Response time is measured in this
                  browser.
                </p>
              </>
            )}
          </section>
        </div>

        {run && (
          <section className="nb-card nb-results" aria-labelledby="nb-b3">
            <div className="nb-section-head">
              <h2 id="nb-b3">03 / Answers</h2>
              <span>Select a row to read the answer</span>
            </div>
            <div className="nb-table-wrap">
              <table className="nb-table">
                <thead>
                  <tr>
                    <th style={{ width: "2.2rem" }} aria-label="Expand" />
                    <th style={{ width: "6.5rem" }}>ID</th>
                    <th>Question</th>
                    <th style={{ width: "7.5rem" }}>Status</th>
                    <th style={{ width: "8.5rem" }}>Type</th>
                    <th style={{ width: "6.5rem" }}>Confidence</th>
                    <th style={{ width: "4.5rem" }}>Sources</th>
                    <th style={{ width: "5rem" }}>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {run.items.map((it, i) => {
                    const open = expanded.has(i);
                    const canOpen = it.status === "done" || it.status === "failed";
                    const rec = it.record;
                    return (
                      <Fragment key={`${it.id}-${i}`}>
                        <tr
                          className={cn(canOpen && "is-clickable", open && "is-open")}
                          onClick={() =>
                            canOpen &&
                            setExpanded((s) => {
                              const n = new Set(s);
                              if (n.has(i)) n.delete(i);
                              else n.add(i);
                              return n;
                            })
                          }
                        >
                          <td>
                            {canOpen && (
                              <button
                                type="button"
                                className="nb-row-toggle"
                                aria-expanded={open}
                                aria-label={`${open ? "Hide" : "Show"} answer for ${it.id}`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setExpanded((s) => {
                                    const n = new Set(s);
                                    if (n.has(i)) n.delete(i);
                                    else n.add(i);
                                    return n;
                                  });
                                }}
                              >
                                {open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
                              </button>
                            )}
                          </td>
                          <td className="nb-td-id">{it.id}</td>
                          <td className="nb-td-q">{it.question}</td>
                          <td>
                            <StatusCell item={it} />
                          </td>
                          <td>{rec && it.status === "done" ? String(rec.type ?? "") : "–"}</td>
                          <td>{rec && it.status === "done" ? String(rec.confidence ?? "") : "–"}</td>
                          <td>{rec && it.status === "done" ? (rec.sources?.length ?? 0) : "–"}</td>
                          <td className="nb-td-num">{rec ? `${rec.response_time_s.toFixed(1)} s` : "–"}</td>
                        </tr>
                        {open && (
                          <tr className="nb-detail-row">
                            <td />
                            <td colSpan={7}>
                              <ResultDetail item={it} />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
