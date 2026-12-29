import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState, useSyncExternalStore } from "react";
import type { AccessKeyStore } from "../../application/access-key";

const KEY_CHARS = /^[A-Za-z0-9_-]+$/;

/** Shown once the server refuses a request for want of a valid API key. */
export function AccessKeyPanel({ store }: { store: AccessKeyStore }) {
  const status = useSyncExternalStore(store.subscribe, store.status);
  const client = useQueryClient();
  const [text, setText] = useState("");
  const [invalid, setInvalid] = useState(false);
  if (status === "open") return null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const key = text.trim();
    if (!key) return;
    const usable = KEY_CHARS.test(key);
    setInvalid(!usable);
    if (!usable) return;
    store.set(key);
    setText("");
    // Cancel first: a request still on its way without the key would otherwise be joined, and its
    // late 401 would stay on the page.
    void client.cancelQueries().then(() => client.invalidateQueries());
  };

  const problem = invalid
    ? "A key has only letters, digits, - and _."
    : status === "rejected"
      ? "That key was not accepted."
      : null;
  return (
    <section aria-labelledby="access-key-title" className="mb-6 rounded border p-4" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
      <h2 id="access-key-title" className="m-0 text-base font-semibold">
        This server needs an access key
      </h2>
      <p className="my-2 text-sm">The key is kept only while this page is open. Reloading asks again.</p>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col text-sm">
          Access key
          <input type="password" autoComplete="off" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} className="w-96 max-w-full rounded border px-2 py-1" />
        </label>
        <button type="submit" className="rounded border px-4 py-2 font-medium" style={{ borderColor: "var(--border)" }}>
          Use key
        </button>
      </form>
      {problem && (
        <p role="alert" className="mb-0 mt-2 text-sm">
          {problem}
        </p>
      )}
    </section>
  );
}
