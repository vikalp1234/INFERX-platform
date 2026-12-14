import type { Provenance } from "../../domain/provenance";
import { ProvenanceBadge } from "./ProvenanceBadge";

/** A resource reading as text (already formatted by the domain) with its provenance badge. */
export function ResourceValue({ label, text, provenance }: { label: string; text: string; provenance: Provenance }) {
  return (
    <span>
      <span className="sr-only">{label}: </span>
      {text}
      <ProvenanceBadge provenance={provenance} />
    </span>
  );
}
