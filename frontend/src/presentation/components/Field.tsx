import { useId } from "react";

export function Field({ label, value, onChange, hint }: { label: string; value: string; onChange: (v: string) => void; hint?: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        inputMode="decimal"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-describedby={hint ? `${id}-hint` : undefined}
        className="rounded border px-2 py-1"
        style={{ borderColor: "var(--border)", background: "var(--surface)" }}
      />
      {hint ? (
        <span id={`${id}-hint`} className="text-xs">
          {hint}
        </span>
      ) : null}
    </div>
  );
}
