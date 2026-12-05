/**
 * NeonBerg dashboard: sidebar, top bar with live backend status, the single-question assistant
 * (welcome -> answer) and batch questions (paste or upload a question file, processed one by one through
 * POST /api/ask, exported to Excel / JSONL). Only one request runs at a time: single questions and batch
 * runs never overlap, so the retrieval server is not overloaded.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { Info } from "lucide-react";
import { IS_MOCK } from "@/api/client";
import { parseQuestionFile, QuestionFileError } from "@/batch/questions";
import { useBatch } from "@/batch/useBatch";
import { AnswerView } from "@/components/answer/AnswerView";
import { BatchView, type StagedFile } from "@/components/batch/BatchView";
import { Composer, type ComposerHandle } from "@/components/composer/Composer";
import { MockBanner } from "@/components/layout/MockBanner";
import { Sidebar } from "@/components/layout/Sidebar";
import { TopBar } from "@/components/layout/TopBar";
import { Hero } from "@/components/welcome/Welcome";
import { useApiClient, useAsk, useElapsed, useHealth } from "@/hooks/useApi";
import { cn } from "@/lib/utils";

type View = "chat" | "batch";

export default function App() {
  const client = useApiClient();
  const { health, recheck } = useHealth(client);
  const { state, ask, cancel, reset } = useAsk(client);
  const batch = useBatch(client);
  const [view, setView] = useState<View>("chat");
  const [draft, setDraft] = useState("");
  const [lastModel, setLastModel] = useState<string | null>(null);
  const [batchTab, setBatchTab] = useState<"paste" | "upload">("paste");
  const [pasteText, setPasteText] = useState("");
  const [staged, setStaged] = useState<StagedFile | null>(null);
  const composer = useRef<ComposerHandle>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const pending = state.status === "pending";
  const elapsed = useElapsed(pending ? state.startedAt : null);
  if (state.status === "done" && state.result.response.model && state.result.response.model !== lastModel) {
    setLastModel(state.result.response.model);
  }

  // after an error or a stop, put the question back into an empty composer so it can be edited and resent
  useEffect(() => {
    if (state.status !== "error") return;
    setDraft((d) => (d.trim() ? d : state.question));
    requestAnimationFrame(() => composer.current?.focus());
  }, [state]);

  // a clarifying question from the assistant: keep the input focused for the reply
  useEffect(() => {
    if (state.status === "done" && state.result.response.type === "clarify") {
      requestAnimationFrame(() => composer.current?.focus());
    }
  }, [state]);

  const submit = useCallback(
    (question: string) => {
      if (!question.trim() || batch.active) return;
      setDraft("");
      setView("chat");
      ask(question);
      window.scrollTo({ top: 0 });
    },
    [ask, batch.active],
  );

  const newQuestion = useCallback(() => {
    reset();
    setDraft("");
    setView("chat");
    window.scrollTo({ top: 0 });
    requestAnimationFrame(() => composer.current?.focus());
  }, [reset]);

  const openBatch = useCallback((tab: "paste" | "upload") => {
    setBatchTab(tab);
    setView("batch");
    window.scrollTo({ top: 0 });
  }, []);

  const loadFile = useCallback(async (file: File) => {
    setBatchTab("upload");
    setView("batch");
    setStaged({ name: file.name, size: file.size });
    try {
      const parsed = await parseQuestionFile(file);
      setStaged({ name: file.name, size: file.size, parsed });
    } catch (e) {
      const msg = e instanceof QuestionFileError ? e.message : "the file could not be read";
      setStaged({ name: file.name, size: file.size, error: msg });
    }
  }, []);

  const pickFile = useCallback(() => fileInput.current?.click(), []);

  const composerEl = (compact: boolean) => (
    <Composer
      ref={composer}
      value={draft}
      onChange={setDraft}
      onSubmit={() => submit(draft)}
      onCancel={cancel}
      pending={pending}
      ready={client !== null}
      compact={compact}
      placeholder={compact ? "Ask another question…" : undefined}
      onMultiple={() => openBatch("paste")}
      onUpload={pickFile}
      blockedReason={batch.active ? "Batch run in progress" : null}
    />
  );

  const screenKey = view === "batch" ? "batch" : state.status === "idle" ? "welcome" : "answer";
  const enter = { opacity: 1, y: 0, transition: { duration: 0.22, ease: "easeOut" as const } };
  const leave = { opacity: 0, transition: { duration: 0.15, ease: "easeIn" as const } };

  return (
    <div className={cn("nb-layout", IS_MOCK && "nb-mock")}>
      <Sidebar
        view={view}
        onNavigate={(v) => (v === "batch" ? openBatch(batchTab) : setView("chat"))}
        batchBusy={batch.active}
        onNewQuestion={newQuestion}
        lastModel={lastModel}
      />
      <main className="nb-main">
        {IS_MOCK && <MockBanner />}
        <TopBar view={screenKey} health={health} onRecheck={recheck} mock={IS_MOCK} />

        <input
          ref={fileInput}
          type="file"
          accept=".xlsx,.jsonl,.txt"
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          data-testid="question-file"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = ""; // allow choosing the same file again
            if (f) loadFile(f);
          }}
        />

        <MotionConfig reducedMotion="user">
          <AnimatePresence mode="wait" initial={false}>
            {screenKey === "welcome" && (
              <motion.div key="welcome" className="nb-welcome" initial={{ opacity: 0, y: 8 }} animate={enter} exit={leave}>
                <div className="nb-welcome-inner">
                  <Hero />
                  {composerEl(false)}
                  <p className="nb-footer">
                    <Info aria-hidden="true" /> Answers are grounded in SFS documents
                    <span className="nb-foot-dot" aria-hidden="true" /> Have a list? Use{" "}
                    <button type="button" className="nb-link" onClick={() => openBatch("paste")}>
                      Multiple questions
                    </button>{" "}
                    or{" "}
                    <button type="button" className="nb-link" onClick={pickFile}>
                      upload .xlsx, .jsonl or .txt
                    </button>
                  </p>
                </div>
              </motion.div>
            )}
            {screenKey === "answer" && state.status !== "idle" && (
              <motion.div
                key="answer"
                className="nb-answer-motion"
                initial={{ opacity: 0, y: 8 }}
                animate={enter}
                exit={leave}
              >
                <AnswerView state={state} elapsed={elapsed} onRetry={submit} onStop={cancel}>
                  {composerEl(true)}
                </AnswerView>
              </motion.div>
            )}
            {screenKey === "batch" && (
              <motion.div key="batch" className="nb-answer-motion" initial={{ opacity: 0, y: 8 }} animate={enter} exit={leave}>
                <BatchView
                  tab={batchTab}
                  onTab={setBatchTab}
                  pasteText={pasteText}
                  onPasteText={setPasteText}
                  staged={staged}
                  onPickFile={pickFile}
                  onDropFile={loadFile}
                  onRemoveFile={() => setStaged(null)}
                  run={batch.run}
                  active={batch.active}
                  blockedReason={pending ? "Wait for the current single question to finish." : null}
                  onStart={(items, source) => batch.start(items, source)}
                  onStop={batch.stop}
                  onClear={batch.clear}
                />
              </motion.div>
            )}
          </AnimatePresence>
        </MotionConfig>
      </main>
    </div>
  );
}
