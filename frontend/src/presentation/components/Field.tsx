import { useId } from "react";

export function Field({ label, value, onChange, hint, disabledReason = null }: { label: string; value: string; onChange: (v: string) => void; hint?: string; disabledReason?: string | null }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        inputMode="decimal"
        value={disabledReason ? "" : value}
        disabled={disabledReason !== null}
        onChange={(e) => onChange(e.target.value)}
        aria-describedby={hint || disabledReason ? `${id}-hint` : undefined}
        className="rounded border px-2 py-1"
        style={{ borderColor: "var(--border)", background: "var(--surface)" }}
      />
      {hint || disabledReason ? (
        <span id={`${id}-hint`} className="text-xs">
          {disabledReason ?? hint}
        </span>
      ) : null}
    </div>
  );
}
