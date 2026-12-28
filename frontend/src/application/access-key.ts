/** The API key the user pasted: held in this page's memory only, never stored. */
export type AccessKeyStatus = "open" | "needed" | "rejected";

export interface AccessKeyStore {
  key(): string | null;
  status(): AccessKeyStatus;
  set(key: string): void;
  /** The server refused a request that was sent with `sentKey` (null: sent without one). */
  refuse(sentKey: string | null): void;
  subscribe(listener: () => void): () => void;
}

export function createAccessKeyStore(): AccessKeyStore {
  let key: string | null = null;
  let status: AccessKeyStatus = "open";
  const listeners = new Set<() => void>();
  const changed = () => listeners.forEach((listener) => listener());
  return {
    key: () => key,
    status: () => status,
    set(next) {
      key = next;
      status = "open";
      changed();
    },
    refuse(sentKey) {
      // A late answer to an older request says nothing about the key held now.
      if (sentKey !== key) return;
      if (sentKey !== null) status = "rejected";
      else if (status === "open") status = "needed";
      else return;
      key = null;
      changed();
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
}
