import { type Experiment } from "../../domain/experiment";
import { formatDateTime } from "../../domain/format";
import { ProvenanceBadge } from "./ProvenanceBadge";

interface Props {
  items: Experiment[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export function ExperimentList({ items, selectedId, onSelect }: Props) {
  return (
    <div className="relative overflow-x-auto">
      <table aria-label="Experiments" className="w-full text-left text-sm">
        <thead>
          <tr>
            {["Name", "Template", "Created", "Measured runs", "Prompt identity or targets", ""].map((h, i) => (
              <th key={`${h}-${i}`} scope="col" className="px-2 py-1">
                {h || <span className="sr-only">Actions</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((e) => (
            <tr key={e.experimentId} className="border-t" style={{ borderColor: "var(--border)", fontWeight: e.experimentId === selectedId ? 600 : 400 }}>
              <td className="px-2 py-1 break-words">
                {e.name}
                {e.source === "demo" ? <ProvenanceBadge provenance="demo" /> : null}
              </td>
              <td className="px-2 py-1">{e.kind === "repeat" ? "Repeat a prompt" : "Context-length sweep"}</td>
              <td className="px-2 py-1 whitespace-nowrap">{formatDateTime(e.createdAt)}</td>
              <td className="px-2 py-1">{e.measuredRuns}</td>
              <td className="px-2 py-1 break-all">
                {e.kind === "repeat" ? (e.promptSha256 ? `SHA-256 ${e.promptSha256.slice(0, 12)}… (${e.promptChars ?? "?"} chars)` : "not recorded") : `${(e.sweepTargets ?? []).join(", ")} tokens`}
              </td>
              <td className="px-2 py-1">
                <button type="button" onClick={() => onSelect(e.experimentId)} aria-label={`Select ${e.name}`} aria-pressed={e.experimentId === selectedId} className="rounded border px-2 py-1" style={{ borderColor: "var(--border)" }}>
                  Select
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
