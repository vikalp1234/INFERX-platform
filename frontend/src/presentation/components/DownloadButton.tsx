import { useState } from "react";
import type { ExportedFile } from "../../domain/benchmark";
import { ErrorAlert, type Failure, toFailure } from "./ErrorAlert";

/** Fetches a file from the adapter, then downloads it through a short-lived Blob URL. */
export function DownloadButton({ label, getFile }: { label: string; getFile: () => Promise<ExportedFile> }) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  const download = async () => {
    setBusy(true);
    setFailure(null);
    try {
      const file = await getFile();
      const url = URL.createObjectURL(new Blob([file.content], { type: file.mime }));
      const link = document.createElement("a");
      link.href = url;
      link.download = file.filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button type="button" onClick={() => void download()} disabled={busy} className="rounded border px-3 py-2 disabled:opacity-60" style={{ borderColor: "var(--border)" }}>
        {label}
      </button>
      {failure ? <ErrorAlert failure={failure} /> : null}
    </>
  );
}
