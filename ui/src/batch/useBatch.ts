/**
 * Sequential batch queue over POST /api/ask (there is no batch endpoint). One request at a time, so the
 * single-GPU retrieval server is never asked twice at once. A failed question is recorded and the run
 * continues; "stop" lets the current question finish and submits nothing further.
 */
import { useCallback, useRef, useState } from "react";
import type { ApiClient } from "@/api/client";
import { asApiError, type OnAnswer } from "@/hooks/useApi";
import { answerRecord, errorRecord, localTimestamp, type BatchRecord } from "./exports";
import type { QuestionItem } from "./questions";

export type ItemStatus = "pending" | "running" | "done" | "failed" | "skipped";

export interface BatchItem extends QuestionItem {
  status: ItemStatus;
  record?: BatchRecord;
  error?: string;
}

export interface BatchRun {
  source: string;
  items: BatchItem[];
  state: "running" | "stopping" | "finished" | "stopped";
  startedAt: number;
  finishedAt?: number;
}

export function useBatch(client: ApiClient | null, onAnswer: OnAnswer) {
  const [run, setRun] = useState<BatchRun | null>(null);
  const stopRef = useRef(false);
  const activeRef = useRef(false);

  const update = (i: number, patch: Partial<BatchItem>) =>
    setRun((r) => (r ? { ...r, items: r.items.map((it, k) => (k === i ? { ...it, ...patch } : it)) } : r));

  const start = useCallback(
    async (questions: QuestionItem[], source: string) => {
      if (!client || activeRef.current || !questions.length) return;
      activeRef.current = true;
      stopRef.current = false;
      setRun({
        source,
        items: questions.map((q) => ({ ...q, status: "pending" })),
        state: "running",
        startedAt: Date.now(),
      });
      for (let i = 0; i < questions.length; i++) {
        if (stopRef.current) {
          setRun((r) =>
            r ? { ...r, items: r.items.map((it, k) => (k >= i ? { ...it, status: "skipped" } : it)) } : r,
          );
          break;
        }
        const { id, question } = questions[i];
        update(i, { status: "running" });
        const started = localTimestamp();
        const t0 = performance.now();
        try {
          const res = await client.ask(question);
          const secs = (performance.now() - t0) / 1000;
          update(i, { status: "done", record: answerRecord(res.raw, id, started, secs) });
          onAnswer(question, res);
        } catch (e) {
          const err = asApiError(e);
          const secs = (performance.now() - t0) / 1000;
          const msg = err.status ? `HTTP ${err.status}: ${err.detail}` : `${err.kind}: ${err.detail}`;
          update(i, { status: "failed", error: msg, record: errorRecord(question, msg, id, started, secs) });
        }
      }
      setRun((r) =>
        r
          ? { ...r, state: r.items.some((it) => it.status === "skipped") ? "stopped" : "finished", finishedAt: Date.now() }
          : r,
      );
      activeRef.current = false;
    },
    [client, onAnswer],
  );

  const stop = useCallback(() => {
    if (!activeRef.current) return;
    stopRef.current = true;
    setRun((r) => (r && r.state === "running" ? { ...r, state: "stopping" } : r));
  }, []);

  const clear = useCallback(() => {
    if (!activeRef.current) setRun(null);
  }, []);

  return { run, start, stop, clear, active: run?.state === "running" || run?.state === "stopping" };
}

export function counts(items: BatchItem[]) {
  const c = { total: items.length, done: 0, failed: 0, pending: 0, running: 0, skipped: 0 };
  for (const it of items) c[it.status]++;
  return c;
}
