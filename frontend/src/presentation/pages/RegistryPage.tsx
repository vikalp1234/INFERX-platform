import { useApi } from "../../application/api-context";
import { useModelStatus } from "../../application/queries";
import { APPROVED_MODEL } from "../../domain/model-catalog";
import { LifecycleControls } from "../components/LifecycleControls";
import { StateBadge } from "../components/StateBadge";

function RevisionCheck({ revision }: { revision: string }) {
  if (useApi().mode === "demo") {
    return <p className="mt-2 text-sm">Demo mode: the status above is synthetic and not compared with the approved pin.</p>;
  }
  if (revision === APPROVED_MODEL.revision) {
    return <p className="mt-2 text-sm">Running revision matches the approved pin</p>;
  }
  return (
    <p role="alert" className="mt-2 rounded px-3 py-2 text-sm" style={{ background: "var(--warn-bg)", color: "var(--warn-fg)" }}>
      The running revision does not match the approved pin. Running: <code className="break-all">{revision}</code>
    </p>
  );
}

export function RegistryPage() {
  const status = useModelStatus();
  return (
    <>
      <h1 className="mb-4 text-2xl font-bold">Model registry</h1>
      <section aria-labelledby="catalog-heading" className="rounded border p-4" style={{ borderColor: "var(--border)" }}>
        <h2 id="catalog-heading" className="text-lg font-semibold">
          Approved model
        </h2>
        <dl className="mt-2 grid gap-1 text-sm">
          <div>
            <dt className="inline font-semibold">Model ID: </dt>
            <dd className="inline break-all">{APPROVED_MODEL.id}</dd>
          </div>
          <div>
            <dt className="inline font-semibold">Pinned revision: </dt>
            <dd className="inline">
              <code className="break-all">{APPROVED_MODEL.revision}</code>
            </dd>
          </div>
          <div>
            <dt className="inline font-semibold">License: </dt>
            <dd className="inline">{APPROVED_MODEL.license}</dd>
          </div>
          <div>
            <dt className="inline font-semibold">Source: </dt>
            <dd className="inline">
              <a href={APPROVED_MODEL.sourceUrl} target="_blank" rel="noopener noreferrer" className="underline">
                huggingface.co/{APPROVED_MODEL.id}
              </a>
            </dd>
          </div>
          <div>
            <dt className="inline font-semibold">Metadata checked: </dt>
            <dd className="inline">{APPROVED_MODEL.metadataChecked}</dd>
          </div>
        </dl>
        <p className="mt-2 text-sm">{APPROVED_MODEL.licenseNote}</p>
        <ul className="mt-2 list-disc pl-5 text-sm">
          {APPROVED_MODEL.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="runtime-heading" aria-busy={status.isPending} className="mt-6 rounded border p-4" style={{ borderColor: "var(--border)" }}>
        <h2 id="runtime-heading" className="text-lg font-semibold">
          Runtime
        </h2>
        {status.isPending && <p>Loading model status…</p>}
        {status.isError && <p role="status">Model status is unavailable.</p>}
        {status.isSuccess && (
          <>
            <p className="mt-2">
              <StateBadge state={status.data.state} /> <span className="ml-2 break-all">{status.data.modelId}</span>
            </p>
            <RevisionCheck revision={status.data.revision} />
            <div className="mt-4">
              <LifecycleControls status={status.data} />
            </div>
          </>
        )}
      </section>
    </>
  );
}
