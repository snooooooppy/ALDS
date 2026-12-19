import { useQuery } from '@tanstack/react-query';
import { packingApi, type PackingBin as Bin } from '@/services/api';
import { ApiError } from '@/services/apiError';

function useStage(
  job: string,
  plan: string,
  active: Bin | undefined,
  stage: number,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ['bins', job, plan, active?.bin_id, stage],
    enabled: !!active && enabled,
    queryFn: async ({ signal }) => {
      if (!active) throw new Error('缺少箱体');
      try {
        return await packingApi.bin(job, plan, active.bin_id, signal, stage);
      } catch (e) {
        if (signal.aborted || (e instanceof ApiError && [404, 409].includes(e.status))) throw e;
        return { ...active, layout_warning: '优化未完成，显示原始摆法' };
      }
    },
    retry: false,
    staleTime: Infinity,
    gcTime: 30000,
  });
}

// Compare the same lexicographic score used to rank layouts within a stage.
function better(current?: Bin, candidate?: Bin) {
  const a = current?.preview_rank;
  const b = candidate?.preview_rank;
  if (!a || !b || a.length !== b.length || !candidate?.layouts?.variant_2) return current;
  const i = b.findIndex((value, index) => value !== a[index]);
  return i >= 0 && b[i] < a[i] ? candidate : current;
}

export function usePreview(job: string, plan: string, active: Bin | undefined, adaptive: boolean) {
  const first = useStage(job, plan, active, 0, true);
  const more = useStage(job, plan, active, 1, adaptive && !!first.data?.search_depth);
  const best = better(first.data, more.data);
  const deep = useStage(
    job,
    plan,
    active,
    2,
    adaptive && !!more.data?.preview_rank && best?.search_depth === 2,
  );
  const final = better(best, deep.data);
  return {
    initial: first.data,
    improved: final !== first.data ? final : undefined,
    isFetching: first.isFetching,
    isSearching: more.isFetching || deep.isFetching,
    error: first.error ?? more.error ?? deep.error,
  };
}
