import { BadgeCheck, Cpu, FileSearch, History, Languages, ListChecks, MessageSquare, PanelLeftClose, PanelLeftOpen, Plus } from "lucide-react";
import { cn } from "@/lib/utils";
import { BrandGlyph } from "@/components/brand/BrandMark";

interface SidebarProps {
  view: "chat" | "batch";
  onNavigate: (view: "chat" | "batch") => void;
  batchBusy: boolean;
  onNewQuestion: () => void;
  /** `model` of the most recent answer, as reported by the backend. */
  lastModel: string | null;
  reduceMotion: boolean;
  onReduceMotion: (reduce: boolean) => void;
  collapsed: boolean;
  onToggle: () => void;
  recent: readonly { id: number; question: string }[];
  selectedId: number | null;
  onRestore: (id: number) => void;
  onClear: () => void;
  pending: boolean;
}

/** Facts about how the assistant answers. Static, true for the pipeline behind /api/ask; not navigation. */
const FACTS = [
  { icon: Languages, text: "Answers in DE · EN · FR · IT" },
  { icon: FileSearch, text: "Cites document and page" },
  { icon: BadgeCheck, text: "Confidence computed by rules" },
];

export function Sidebar({
  view, onNavigate, batchBusy, onNewQuestion, lastModel,
  reduceMotion, onReduceMotion, collapsed, onToggle, recent, selectedId, onRestore, onClear, pending,
}: SidebarProps) {
  const toggleLabel = collapsed ? "Expand sidebar" : "Collapse sidebar";
  const ToggleIcon = collapsed ? PanelLeftOpen : PanelLeftClose;

  return (
    <aside className="nb-sidebar" aria-label="NeonBerg">
      <div className="nb-brand">
        <div className="nb-brandmark">
          <BrandGlyph />
        </div>
        <div className="nb-brand-text">
          <div className="nb-brandname">NeonBerg</div>
          <div className="nb-brandsub">SFS Product Intelligence</div>
        </div>
        <button
          type="button"
          className="nb-sidebar-toggle"
          onClick={onToggle}
          aria-expanded={!collapsed}
          aria-controls="nb-sidebar-details"
          aria-label={toggleLabel}
          title={toggleLabel}
        >
          <ToggleIcon aria-hidden="true" />
        </button>
      </div>

      <button type="button" className="nb-new" onClick={onNewQuestion} aria-label="New question" title="New question">
        <Plus className="size-[18px]" aria-hidden="true" />
        <span className="nb-new-label">New question</span>
      </button>

      <div className="nb-side-label nb-workspace-label">Workspace</div>
      <nav className="nb-nav" aria-label="Workspace">
        <button
          type="button"
          className={cn(view === "chat" && "is-active")}
          aria-current={view === "chat" ? "page" : undefined}
          onClick={() => onNavigate("chat")}
          aria-label="Ask a question"
          title="Ask a question"
        >
          <MessageSquare aria-hidden="true" />
          <span>Ask a question</span>
        </button>
        <button
          type="button"
          className={cn(view === "batch" && "is-active")}
          aria-current={view === "batch" ? "page" : undefined}
          onClick={() => onNavigate("batch")}
          aria-label={batchBusy ? "Batch questions, batch running" : "Batch questions"}
          title="Batch questions"
        >
          <ListChecks aria-hidden="true" />
          <span>Batch questions</span>
          {batchBusy && <span className="nb-nav-dot" aria-hidden="true" />}
        </button>
      </nav>

      <div id="nb-sidebar-details" className="nb-sidebar-details" inert={collapsed} aria-hidden={collapsed}>
        <div className="nb-sidebar-details-inner">
          <section className="nb-history" aria-labelledby="nb-recent-label">
            <div className="nb-history-heading">
              <h2 id="nb-recent-label" className="nb-side-label">Recent questions</h2>
              <button
                type="button"
                className="nb-history-clear"
                onClick={onClear}
                disabled={recent.length === 0}
                aria-label="Clear history"
                title="Clear history"
              >
                Clear
              </button>
            </div>
            {recent.length === 0 ? (
              <p className="nb-history-note">No recent questions yet.</p>
            ) : (
              <>
                {pending && <p id="nb-history-pending" className="nb-history-note">Recent answers are available when this request finishes.</p>}
                <ul className="nb-history-list">
                  {recent.map(({ id, question }) => (
                    <li key={id}>
                      <button
                        type="button"
                        className="nb-history-entry"
                        aria-current={selectedId === id && view === "chat" ? "true" : undefined}
                        disabled={pending}
                        aria-describedby={pending ? "nb-history-pending" : undefined}
                        title={question}
                        onClick={() => onRestore(id)}
                      >
                        <History aria-hidden="true" />
                        <span>{question}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>

          <div className="nb-side-label">How it answers</div>
          <ul className="nb-side-facts">
            {FACTS.map(({ icon: Icon, text }) => (
              <li key={text}>
                <Icon aria-hidden="true" />
                {text}
              </li>
            ))}
          </ul>
          <label className="nb-motion-setting">
            <input type="checkbox" checked={reduceMotion} onChange={(event) => onReduceMotion(event.target.checked)} />
            Reduce animations
          </label>
        </div>
      </div>

      <div className="nb-side-bottom">
        <div className="nb-engine">
          <div className="nb-engine-icon" aria-hidden="true">
            <Cpu className="size-4" />
          </div>
          <div className="nb-engine-text">
            <div className="nb-engine-name">Apertus v1.5</div>
            <div className="nb-engine-sub">{lastModel ? `Last answer: ${lastModel}` : "Model reported with each answer"}</div>
          </div>
        </div>
        <p className="nb-side-note">
          Hack Apertus Basel 2026
          <br />
          Team NeonBerg
        </p>
      </div>
    </aside>
  );
}
