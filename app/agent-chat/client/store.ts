import { useSyncExternalStore } from "react";

/**
 * State that outlives a component. Paseo keeps a screen mounted, hidden, after Mike leaves it, and
 * may mount another when he comes back: with their state here, all of them show the same thing.
 */
function store<T extends object>(value: T) {
  const listeners = new Set<() => void>();
  return {
    get: () => value,
    set(change: Partial<T>) {
      value = { ...value, ...change };
      for (const tell of listeners) tell();
    },
    use: () =>
      useSyncExternalStore(
        (tell) => {
          listeners.add(tell);
          return () => listeners.delete(tell);
        },
        () => value,
      ),
  };
}

export const chat = store({
  board: null as string | null,
  /** Member IDs of the agents he is talking to. */
  picked: [] as string[],
  text: "",
  sending: false,
  error: null as string | null,
  /** Only the sidebar item is told which screen is showing. Without the item, assume it is. */
  showing: true,
});
