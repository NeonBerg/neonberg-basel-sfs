import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  createApiClient,
  type ApiClient,
  type AskResult,
  type HealthResponse,
} from "@/api/client";

export function asApiError(e: unknown): ApiError {
  return e instanceof ApiError ? e : new ApiError("network", e instanceof Error ? e.message : String(e));
}

export function useApiClient(): ApiClient | null {
  const [client, setClient] = useState<ApiClient | null>(null);
  useEffect(() => {
    let live = true;
    createApiClient().then((c) => live && setClient(c));
    return () => {
      live = false;
    };
  }, []);
  return client;
}

export type HealthState =
  | { status: "checking"; last?: HealthResponse }
  | { status: "ok"; data: HealthResponse; checkedAt: Date }
  | { status: "error"; error: ApiError; checkedAt: Date };

/** GET /api/health on mount and every intervalMs; recheck() on demand. */
export function useHealth(client: ApiClient | null, intervalMs = 30_000) {
  const [health, setHealth] = useState<HealthState>({ status: "checking" });

  const recheck = useCallback(async () => {
    if (!client) return;
    setHealth((h) => ({ status: "checking", last: h.status === "ok" ? h.data : undefined }));
    try {
      setHealth({ status: "ok", data: await client.health(), checkedAt: new Date() });
    } catch (e) {
      setHealth({ status: "error", error: asApiError(e), checkedAt: new Date() });
    }
  }, [client]);

  useEffect(() => {
    if (!client) return;
    recheck();
    const id = setInterval(recheck, intervalMs);
    return () => clearInterval(id);
  }, [client, recheck, intervalMs]);

  return { health, recheck };
}

export type OnAnswer = (question: string, result: AskResult) => void;

export type AskState =
  | { status: "idle" }
  | { status: "pending"; question: string; startedAt: number }
  | { status: "done"; question: string; result: AskResult }
  | { status: "error"; question: string; error: ApiError };

/**
 * POST /api/ask with cancel and reset. A response that arrives after cancel() or reset() is ignored, so a
 * "New question" during a slow answer cannot bring the old answer back.
 */
export function useAsk(client: ApiClient | null, onAnswer: OnAnswer) {
  const [state, setState] = useState<AskState>({ status: "idle" });
  const abortRef = useRef<AbortController | null>(null);
  const seq = useRef(0);

  const ask = useCallback(
    async (question: string) => {
      const q = question.trim();
      if (!client || !q || abortRef.current) return;
      const id = ++seq.current;
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setState({ status: "pending", question: q, startedAt: performance.now() });
      try {
        const result = await client.ask(q, { signal: ctrl.signal });
        if (id !== seq.current) return;
        if (ctrl.signal.aborted) throw new ApiError("aborted", "Request stopped");
        setState({ status: "done", question: q, result });
        onAnswer(q, result);
      } catch (e) {
        if (id === seq.current) setState({ status: "error", question: q, error: asApiError(e) });
      } finally {
        if (id === seq.current) abortRef.current = null;
      }
    },
    [client, onAnswer],
  );

  /** Stop waiting; the screen shows the request as cancelled. */
  const cancel = useCallback(() => abortRef.current?.abort(), []);

  /** Back to the welcome screen; an in-flight request is aborted and its result discarded. */
  const reset = useCallback(() => {
    seq.current++;
    abortRef.current?.abort();
    abortRef.current = null;
    setState({ status: "idle" });
  }, []);

  useEffect(() => () => abortRef.current?.abort(), []);

  const restore = useCallback((question: string, result: AskResult) => {
    if (abortRef.current) return false;
    setState({ status: "done", question, result });
    return true;
  }, []);

  return { state, ask, cancel, reset, restore };
}

/** Seconds since `startedAt` (performance.now() based), updated every 100 ms while active. */
export function useElapsed(startedAt: number | null): number {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    if (startedAt === null) return;
    setNow(performance.now());
    const id = setInterval(() => setNow(performance.now()), 100);
    return () => clearInterval(id);
  }, [startedAt]);
  return startedAt === null ? 0 : Math.max(0, (now - startedAt) / 1000);
}
