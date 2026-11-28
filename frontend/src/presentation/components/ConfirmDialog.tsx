import { type KeyboardEvent, type RefObject, useEffect, useId, useRef } from "react";

interface Props {
  title: string;
  description: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
  /** Focus returns here when the dialog closes. */
  returnFocusTo: RefObject<HTMLElement | null>;
}

/** Minimal modal: labelled, focus starts on Cancel, Tab cycles inside, Escape cancels. */
export function ConfirmDialog({ title, description, confirmLabel, onConfirm, onCancel, returnFocusTo }: Props) {
  const titleId = useId();
  const descId = useId();
  const cancel = useRef<HTMLButtonElement>(null);
  const confirm = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    cancel.current?.focus();
    const target = returnFocusTo.current;
    return () => target?.focus();
  }, [returnFocusTo]);

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      onCancel();
    } else if (event.key === "Tab") {
      const first = cancel.current;
      const last = confirm.current;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }
  };

  return (
    <div className="fixed inset-0 z-10 flex items-center justify-center p-4" style={{ background: "rgb(0 0 0 / 0.5)" }}>
      <div role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={descId} onKeyDown={onKeyDown} className="w-full max-w-md rounded border p-4" style={{ background: "var(--bg)", borderColor: "var(--border)" }}>
        <h2 id={titleId} className="text-lg font-semibold">
          {title}
        </h2>
        <p id={descId} className="mt-2 text-sm">
          {description}
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <button ref={cancel} type="button" onClick={onCancel} className="rounded border px-3 py-2" style={{ borderColor: "var(--border)" }}>
            Cancel
          </button>
          <button ref={confirm} type="button" onClick={onConfirm} className="rounded px-3 py-2 font-semibold" style={{ background: "var(--err-bg)", color: "var(--err-fg)" }}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
