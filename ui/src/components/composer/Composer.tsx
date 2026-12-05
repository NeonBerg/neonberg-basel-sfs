import { forwardRef, useImperativeHandle, useLayoutEffect, useRef } from "react";
import { ArrowUp, FileText, Globe, ListPlus, Paperclip, Square } from "lucide-react";
import { cn } from "@/lib/utils";

export interface ComposerHandle {
  focus: () => void;
}

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onCancel: () => void;
  pending: boolean;
  /** False until the API client is ready. */
  ready: boolean;
  compact?: boolean;
  placeholder?: string;
  /** Opens the batch screen with the paste box. */
  onMultiple?: () => void;
  /** Opens the file picker for a question file (.xlsx / .jsonl / .txt). */
  onUpload?: () => void;
  /** Sending is not possible right now (e.g. a batch run is using the assistant). */
  blockedReason?: string | null;
}

/** Show a character count once a question gets this long (there is no limit in the API contract). */
const COUNT_FROM = 400;

/**
 * Premium question composer. Enter sends, Shift+Enter adds a line (Enter during IME composition is left to
 * the IME), Escape stops waiting for a pending answer. One question at a time: sending is disabled for blank
 * input and while a request is pending.
 */
export const Composer = forwardRef<ComposerHandle, ComposerProps>(function Composer(
  { value, onChange, onSubmit, onCancel, pending, ready, compact, placeholder, onMultiple, onUpload, blockedReason },
  ref,
) {
  const area = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => ({ focus: () => area.current?.focus() }), []);

  // grow with the text up to the CSS max-height, then scroll inside
  useLayoutEffect(() => {
    const el = area.current;
    if (!el || CSS.supports("field-sizing", "content")) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);

  const canSend = ready && !pending && !blockedReason && value.trim().length > 0;

  return (
    <div data-has-text={value.length > 0} className={cn("nb-composer-shell", pending && "is-busy")}>
      <div className="nb-composer-glow" aria-hidden="true" />
      <form
        className={cn("nb-composer", compact && "nb-composer--compact")}
        data-busy={pending}
        aria-busy={pending}
        onSubmit={(e) => {
          e.preventDefault();
          if (canSend) onSubmit();
        }}
      >
        <label htmlFor="nb-question" className="sr-only">
          Your technical question
        </label>
        <textarea
          id="nb-question"
          ref={area}
          rows={compact ? 1 : 2}
          value={value}
          placeholder={placeholder ?? "Ask a technical question about SFS products…"}
          aria-describedby="nb-composer-hint"
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              // keyCode 229: Enter that confirms an IME composition (Safari reports isComposing=false there)
              if (e.nativeEvent.isComposing || e.keyCode === 229) return;
              e.preventDefault();
              if (canSend) onSubmit();
            } else if (e.key === "Escape" && pending) {
              e.preventDefault();
              onCancel();
            }
          }}
        />
        <div className="nb-composer-bottom">
          <div className="nb-composer-meta">
            {onUpload && (
              <button
                type="button"
                className="nb-tool"
                onClick={onUpload}
                title="Upload a question file (.xlsx, .jsonl or .txt)"
                aria-label="Upload a question file"
              >
                <Paperclip aria-hidden="true" />
              </button>
            )}
            {onMultiple && (
              <button
                type="button"
                className="nb-tool nb-tool--label"
                onClick={onMultiple}
                title="Paste several questions, one per line"
              >
                <ListPlus aria-hidden="true" /> Multiple questions
              </button>
            )}
            <span className="nb-pill">
              <FileText aria-hidden="true" /> Document-grounded
            </span>
            <span className="nb-pill nb-pill--secondary">
              <Globe aria-hidden="true" /> DE · EN · FR · IT
            </span>
            {value.length >= COUNT_FROM && (
              <span className="nb-count" aria-live="polite">
                {value.length.toLocaleString()} characters
              </span>
            )}
          </div>
          <div className="nb-composer-actions">
            <span id="nb-composer-hint" className="nb-hints">
              {blockedReason ? (
                <span className="nb-blocked">{blockedReason}</span>
              ) : pending ? (
                <>
                  <kbd>Esc</kbd> stop
                </>
              ) : (
                <>
                  <kbd>Enter</kbd> send <span className="nb-hint-sep" aria-hidden="true" /> <kbd>Shift</kbd>+
                  <kbd>Enter</kbd> new line
                </>
              )}
            </span>
            {pending ? (
              <button
                type="button"
                className="nb-stop"
                onClick={onCancel}
                title="Stop waiting for this answer (Esc)"
              >
                <Square aria-hidden="true" /> Stop
              </button>
            ) : (
              <button
                type="submit"
                className="nb-send"
                disabled={!canSend}
                aria-label="Send question"
                title={canSend ? "Send (Enter)" : "Type a question to send"}
              >
                <span className="nb-send-label">Ask</span>
                <ArrowUp aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      </form>
    </div>
  );
});
