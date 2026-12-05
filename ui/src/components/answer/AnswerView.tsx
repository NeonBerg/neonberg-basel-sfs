/**
 * Answer screen: the question, then the loader, an error with recovery, or the answer card.
 * Shows only what /api/ask returns; citation markers stay as written (they are not indexes into `sources`).
 */
import type { ReactNode } from "react";
import { AlertTriangle, CircleSlash, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NeonLoader } from "@/components/loader/NeonLoader";
import type { ApiErrorKind } from "@/api/client";
import { AnswerCard } from "./AnswerCard";
import type { AskState } from "@/hooks/useApi";

const ERROR_TITLE: Record<ApiErrorKind, string> = {
  http: "The assistant returned an error",
  network: "The assistant could not be reached",
  timeout: "No answer in time",
  aborted: "Request stopped",
  contract: "Unexpected response from the assistant",
};

interface AnswerViewProps {
  state: Exclude<AskState, { status: "idle" }>;
  elapsed: number;
  onRetry: (question: string) => void;
  onStop: () => void;
  children: ReactNode; // the composer
}

export function AnswerView({ state, elapsed, onRetry, onStop, children }: AnswerViewProps) {
  return (
    <div className="nb-answer-screen">
      <div className="nb-answer-inner">
        {state.status !== "done" && <div className="nb-user-msg">{state.question}</div>}

        {state.status === "pending" && <NeonLoader elapsed={elapsed} onStop={onStop} />}

        {state.status === "error" && (
          <section className="nb-panel text-sm" role="alert" data-testid="error">
            {state.error.kind === "aborted" ? (
              <>
                <p className="flex items-center gap-2 font-medium">
                  <CircleSlash className="size-4 text-muted-foreground" aria-hidden="true" /> Request stopped
                </p>
                <p className="nb-cancel-note">
                  Your browser stopped waiting for this answer. The server may still finish processing it. Your
                  question is back in the box below.
                </p>
              </>
            ) : (
              <>
                <p className="flex items-center gap-2 font-medium text-destructive">
                  <AlertTriangle className="size-4" aria-hidden="true" />
                  {ERROR_TITLE[state.error.kind]}
                  {state.error.status ? ` · HTTP ${state.error.status}` : ""}
                </p>
                <p className="mt-1">{state.error.detail}</p>
                <p className="nb-cancel-note">Your question is back in the box below.</p>
              </>
            )}
            <Button variant="outline" size="sm" className="mt-3" onClick={() => onRetry(state.question)}>
              <RotateCw aria-hidden="true" /> Ask again
            </Button>
          </section>
        )}

        {state.status === "done" && (
          <AnswerCard
            question={state.question}
            response={state.result.response}
            clientMs={state.result.clientMs}
            warnings={state.result.warnings}
          />
        )}

        <div className="nb-answer-bottom">
          {children}
          <p className="nb-footer">Always check the cited source documents before technical decisions.</p>
        </div>
      </div>
    </div>
  );
}
