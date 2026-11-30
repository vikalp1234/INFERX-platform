import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ModelStatus } from "../domain/model";
import { useApi } from "./api-context";
import { MODEL_STATUS_KEY } from "./queries";

function useModelMutation(action: "load" | "unload") {
  const api = useApi();
  const client = useQueryClient();
  return useMutation<ModelStatus, Error, void>({
    mutationFn: () => (action === "load" ? api.loadModel() : api.unloadModel()),
    onSettled: () => client.invalidateQueries({ queryKey: MODEL_STATUS_KEY }),
  });
}

export const useLoadModel = () => useModelMutation("load");
export const useUnloadModel = () => useModelMutation("unload");
