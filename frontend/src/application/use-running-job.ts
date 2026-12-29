import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

/** Looks for a job that is already running on the server (for example after a page reload) and
 * hands it to `adopt`. A query rather than a plain effect, so that entering an access key, which
 * invalidates all queries, asks again. Nothing is cached between visits. */
export function useRunningJob<T>(queryKey: readonly unknown[], list: () => Promise<T[]>, isActive: (job: T) => boolean, adopt: (job: T) => void) {
  const { data } = useQuery<T[]>({
    queryKey,
    queryFn: list,
    retry: false,
    gcTime: 0,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const latest = useRef({ isActive, adopt });
  useEffect(() => {
    latest.current = { isActive, adopt };
  });
  useEffect(() => {
    const active = data?.find(latest.current.isActive);
    if (active !== undefined) latest.current.adopt(active);
  }, [data]);
}
