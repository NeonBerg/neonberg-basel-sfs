import { BadgeCheck, Cpu, FileSearch, Languages, ListChecks, MessageSquare, Plus } from "lucide-react";
import { cn } from "@/lib/utils";
import { BrandGlyph } from "@/components/brand/BrandMark";

interface SidebarProps {
  view: "chat" | "batch";
  onNavigate: (view: "chat" | "batch") => void;
  batchBusy: boolean;
  onNewQuestion: () => void;
  /** `model` of the most recent answer, as reported by the backend. */
  lastModel: string | null;
}

/** Facts about how the assistant answers. Static, true for the pipeline behind /api/ask; not navigation. */
const FACTS = [
  { icon: Languages, text: "Answers in DE · EN · FR · IT" },
  { icon: FileSearch, text: "Cites document and page" },
  { icon: BadgeCheck, text: "Confidence computed by rules" },
];

export function Sidebar({ view, onNavigate, batchBusy, onNewQuestion, lastModel }: SidebarProps) {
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
      </div>

      <button type="button" className="nb-new" onClick={onNewQuestion} aria-label="New question" title="New question">
        <Plus className="size-[18px]" aria-hidden="true" />
        <span className="nb-new-label">New question</span>
      </button>

      <div className="nb-side-label">Workspace</div>
      <nav className="nb-nav" aria-label="Workspace">
        <button
          type="button"
          className={cn(view === "chat" && "is-active")}
          aria-current={view === "chat" ? "page" : undefined}
          onClick={() => onNavigate("chat")}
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
          title="Batch questions"
        >
          <ListChecks aria-hidden="true" />
          <span>Batch questions</span>
          {batchBusy && <span className="nb-nav-dot" aria-label="batch running" />}
        </button>
      </nav>

      <div className="nb-side-label">How it answers</div>
      <ul className="nb-side-facts">
        {FACTS.map(({ icon: Icon, text }) => (
          <li key={text}>
            <Icon aria-hidden="true" />
            {text}
          </li>
        ))}
      </ul>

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
