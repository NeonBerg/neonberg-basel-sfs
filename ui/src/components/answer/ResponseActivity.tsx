import {
  Activity, ChevronDown, CornerDownRight, MessageSquareText, PencilLine, Search, Timer,
  type LucideIcon,
} from "lucide-react";
import type { AskResponse } from "@/api/types";

const knownStages = new Map<string, { label: string; Icon: LucideIcon }>([
  ["rewrite", { label: "Query rewriting", Icon: PencilLine }],
  ["retrieve", { label: "Retrieval", Icon: Search }],
  ["generate", { label: "Answer generation", Icon: MessageSquareText }],
  ["fallback", { label: "Fallback", Icon: CornerDownRight }],
]);

const durationNumber = new Intl.NumberFormat("en", { maximumSignificantDigits: 4 });

function isDuration(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function formatDuration(seconds: number) {
  return seconds > 0 && seconds < 1
    ? `${durationNumber.format(seconds * 1000)} ms`
    : `${durationNumber.format(seconds)} s`;
}

function measuredStages(timings: AskResponse["timings_s"]) {
  const rows = [];
  // Keep familiar stages in pipeline order and retain additional backend timing keys verbatim.
  for (const key of new Set([...knownStages.keys(), ...Object.keys(timings)])) {
    const seconds = timings[key];
    if (key === "total" || !isDuration(seconds)) continue;
    const { label, Icon } = knownStages.get(key) ?? { label: key, Icon: Timer };
    rows.push({ key, label, Icon, seconds });
  }
  return rows;
}

interface ResponseActivityProps {
  response: AskResponse;
  clientMs?: number;
  warnings: string[];
}

export function ResponseActivity({ response, clientMs, warnings }: ResponseActivityProps) {
  const stages = measuredStages(response.timings_s);
  const longest = stages.reduce((max, stage) => Math.max(max, stage.seconds), 0);
  const total = response.timings_s.total;

  return (
    <details className="nb-activity">
      <summary>
        <span className="nb-activity-glyph" aria-hidden="true"><Activity /></span>
        <span className="nb-activity-title">Response activity</span>
        <span className="nb-activity-total">
          Server total <strong>{isDuration(total) ? formatDuration(total) : "Unavailable"}</strong>
        </span>
        <ChevronDown className="nb-activity-chevron" aria-hidden="true" />
      </summary>

      <div className="nb-activity-content">
        {stages.length > 0 ? (
          <>
            <div className="nb-activity-caption">
              <strong>Stage durations</strong>
              {longest > 0 && <span>Bars relative to the longest stage</span>}
            </div>
            <ul className="nb-activity-stages" aria-label="Measured stage durations">
              {stages.map(({ key, label, Icon, seconds }) => (
                <li key={key}>
                  <span className="nb-stage-glyph" aria-hidden="true"><Icon /></span>
                  <span className="nb-stage-name">{label}</span>
                  <span className="nb-stage-track" aria-hidden="true">
                    <span style={{ width: `${longest > 0 ? (seconds / longest) * 100 : 0}%` }} />
                  </span>
                  <span className="nb-stage-duration">{formatDuration(seconds)}</span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="nb-activity-empty">No individual stage durations were reported.</p>
        )}

        <dl className="nb-activity-metadata">
          <div><dt>Model</dt><dd>{response.model || "Not reported"}</dd></div>
          <div><dt>Prompt version</dt><dd>{response.prompt_version || "Not reported"}</dd></div>
          {isDuration(clientMs) && (
            <div><dt>Browser round trip</dt><dd>{formatDuration(clientMs / 1000)}</dd></div>
          )}
          {warnings.length > 0 && (
            <div className="nb-activity-warnings"><dt>Contract warnings</dt><dd>{warnings.join("; ")}</dd></div>
          )}
        </dl>
      </div>
    </details>
  );
}
