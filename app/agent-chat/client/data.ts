import { useRpc, useSubscription } from "@getpaseo/plugin/client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { boardsRpc, changesSubscription } from "../shared/rpc";

/** Every board with its unread count, refreshed as soon as anyone writes. */
export function useBoards() {
  const load = useRpc(boardsRpc);
  const cache = useQueryClient();
  const live = useSubscription(changesSubscription, {}, () => {
    void cache.invalidateQueries({ queryKey: ["agent-chat", "boards"] });
    void cache.invalidateQueries({ queryKey: ["agent-chat", "read"] });
  });
  return useQuery({
    queryKey: ["agent-chat", "boards"],
    queryFn: () => load({}),
    // The subscription is what makes it live; without it, ask now and then.
    refetchInterval: live.status === "live" ? false : 5000,
    retry: false,
  });
}
