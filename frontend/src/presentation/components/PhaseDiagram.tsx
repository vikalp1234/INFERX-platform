/** A conceptual diagram only: it carries no numbers and is not derived from any run. */
export function PhaseDiagram() {
  const label = "Illustrative diagram: the prompt goes through prefill, which fills the key-value cache; then decode repeats one token at a time, reading and extending the cache, until a stop condition.";
  return (
    <figure className="m-0 grid gap-2">
      <svg role="img" aria-label={label} viewBox="0 0 640 140" className="w-full max-w-2xl" style={{ color: "var(--fg)" }}>
        <g fill="none" stroke="currentColor" strokeWidth="2">
          <rect x="10" y="40" width="150" height="60" rx="6" />
          <rect x="250" y="40" width="150" height="60" rx="6" />
          <rect x="470" y="40" width="150" height="60" rx="6" />
          <path d="M160 70 H250 M400 70 H470" />
          <path d="M285 40 C285 8 365 8 365 40" strokeDasharray="4 4" />
        </g>
        <g fill="currentColor" fontSize="14" textAnchor="middle">
          <text x="85" y="76">Prefill</text>
          <text x="325" y="76">Decode loop</text>
          <text x="545" y="76">Stop</text>
          <text x="325" y="125">KV cache grows each step</text>
        </g>
      </svg>
      <figcaption className="text-sm font-semibold">Illustrative, not measured</figcaption>
    </figure>
  );
}
