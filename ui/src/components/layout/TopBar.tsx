import { ChevronRight, FlaskConical } from "lucide-react";
import type { HealthState } from "@/hooks/useApi";
import { cn } from "@/lib/utils";

interface TopBarProps {
  view: "welcome" | "answer" | "batch";
  health: HealthState;
  onRecheck: () => void;
  mock: boolean;
}

function describe(health: HealthState, mock: boolean): { dot: string; label: string; detail: string; title: string } {
  if (mock) {
    // mock mode never claims a real backend connection
    if (health.status === "error")
      return { dot: "nb-dot--down", label: "Mock: backend unreachable (simulated)", detail: "", title: health.error.message };
    return {
      dot: "nb-dot--mock",
      label: "Mock environment · backend not connected",
      detail: "",
      title: "Synthetic fixtures only; no request reaches the real API",
    };
  }
  const time = (d: Date) => d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  switch (health.status) {
    case "checking":
      return { dot: "nb-dot--checking", label: "Checking backend", detail: "", title: "Contacting /api/health" };
    case "ok": {
      const { ok, retrieval } = health.data;
      const at = `checked ${time(health.checkedAt)}`;
      if (ok && retrieval) return { dot: "nb-dot--ok", label: "Backend online", detail: "· retrieval ready", title: at };
      if (ok) return { dot: "nb-dot--warn", label: "Retrieval unavailable", detail: "", title: `API up, retrieval server down; ${at}` };
      return { dot: "nb-dot--warn", label: "Backend not ready", detail: "", title: at };
    }
    case "error":
      return {
        dot: "nb-dot--down",
        label: "Backend unreachable",
        detail: "",
        title: `${health.error.message}; checked ${time(health.checkedAt)}`,
      };
  }
}

export function TopBar({ view, health, onRecheck, mock }: TopBarProps) {
  const s = describe(health, mock);
  return (
    <header className="nb-top">
      <div className="nb-crumb">
        <strong>SFS</strong>
        <span className="nb-sep" aria-hidden="true" />
        <span className="nb-sub">Product Knowledge</span>
        <ChevronRight className="nb-chev" aria-hidden="true" />
        <span className="nb-here">
          {view === "welcome" ? "Assistant" : view === "answer" ? "Assistant / Answer" : "Batch questions"}
        </span>
      </div>
      <div className="nb-top-right">
        {mock && (
          <span className="nb-tag nb-tag--mock">
            <FlaskConical aria-hidden="true" /> MOCK
          </span>
        )}
        <button
          type="button"
          className="nb-tag nb-health"
          onClick={onRecheck}
          title={`${s.title}. Click to check again.`}
          aria-label={`Backend status: ${s.label}. Check again.`}
        >
          <span className={cn("nb-dot", s.dot)} aria-hidden="true" />
          <span aria-live="polite">{s.label}</span>
          {s.detail && <span className="nb-tag-detail">{s.detail}</span>}
        </button>
      </div>
    </header>
  );
}
