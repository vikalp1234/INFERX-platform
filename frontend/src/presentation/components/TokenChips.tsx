import type { TokenPiece } from "../../domain/tokenize";
import { visibleToken } from "../../domain/timeline";

/** Tokens as text chips. Whitespace and control characters are made visible; nothing is HTML. */
export function TokenChips({ tokens }: { tokens: TokenPiece[] }) {
  return (
    <ol aria-label="Tokens" className="m-0 flex list-none flex-wrap gap-2 p-0">
      {tokens.map((t, i) => (
        <li key={`${i}-${t.id}`} className="rounded border px-2 py-1 font-mono text-sm" style={{ borderColor: "var(--border)" }}>
          <span>{visibleToken(t.text)}</span> <small className="text-xs" style={{ color: "var(--muted)" }}>{t.id}</small>
        </li>
      ))}
    </ol>
  );
}
