/** 合格成品目录查询与动作：同步中短轮询，稳定后低频刷新。 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useProject } from '../projects/ProjectProvider'
import { projectQueryKey } from '../projects/scope'
import { rejectPendingTask, retryCaptureTask, returnRejectionToMaterials } from '../quality/api'
import { fetchDeliveryStatus, fetchDeliveryStores, markTaskReview, revealDelivery, triggerDeliverySync } from './api'
import type { DeliveryOrder, DeliverySort } from './types'

export const deliveryKeys = (projectId: string) => ({
  status: projectQueryKey(projectId, 'delivery', 'status'),
  stores: (page: number, size: number, q: string, batchId: string, sort: DeliverySort, order: DeliveryOrder) =>
    projectQueryKey(projectId, 'delivery', 'stores', page, size, q, batchId, sort, order),
})

export function useDeliveryStatus() {
  const { projectId } = useProject()
  return useQuery({
    queryKey: projectId ? deliveryKeys(projectId).status : ['project', '', 'delivery', 'status'],
    queryFn: ({ signal }) => fetchDeliveryStatus(signal, projectId),
    enabled: Boolean(projectId),
    refetchInterval: (query) => {
      const state = query.state.data?.state
      return state === 'initializing' || state === 'syncing' ? 3000 : 30000
    },
  })
}

export function useDeliveryStores(
  params: { page: number; size: number; q: string; batchId: string; sort: DeliverySort; order: DeliveryOrder },
  enabled = true,
) {
  const { projectId } = useProject()
  return useQuery({
    queryKey: projectId
      ? deliveryKeys(projectId).stores(params.page, params.size, params.q, params.batchId, params.sort, params.order)
      : ['project', '', 'delivery', 'stores'],
    queryFn: ({ signal }) => fetchDeliveryStores(params, signal, projectId),
    enabled: enabled && Boolean(projectId),
    placeholderData: (previous, previousQuery) => previousQuery?.queryKey[0] === 'project' && previousQuery.queryKey[1] === projectId ? previous : undefined,
  })
}

export function useDeliveryActions() {
  const queryClient = useQueryClient()
  const { projectId } = useProject()
  const refresh = () => {
    if (projectId) void queryClient.invalidateQueries({ queryKey: projectQueryKey(projectId, 'delivery') })
  }
  return {
    sync: useMutation({ mutationFn: () => triggerDeliverySync(projectId), onSuccess: refresh }),
    reveal: useMutation({ mutationFn: () => revealDelivery(projectId) }),
  }
}

export function useQualifiedStoreActions() {
  const queryClient = useQueryClient()
  const { projectId } = useProject()
  const invalidateAll = () => {
    if (!projectId) return
    void queryClient.invalidateQueries({ queryKey: projectQueryKey(projectId, 'delivery') })
    void queryClient.invalidateQueries({ queryKey: projectQueryKey(projectId, 'reviews') })
    void queryClient.invalidateQueries({ queryKey: projectQueryKey(projectId, 'rejections') })
    void queryClient.invalidateQueries({ queryKey: projectQueryKey(projectId, 'hub') })
  }
  return {
    markReview: useMutation({
      mutationFn: (taskId: string) => markTaskReview(taskId, projectId),
      onSuccess: invalidateAll,
    }),
    reject: useMutation({
      mutationFn: (input: { taskId: string; reason: string; detail: string }) =>
        rejectPendingTask(input.taskId, input.reason, input.detail, projectId),
      onSuccess: invalidateAll,
    }),
    returnToMaterials: useMutation({
      mutationFn: (taskId: string) => returnRejectionToMaterials(taskId, projectId),
      onSuccess: invalidateAll,
    }),
    retry: useMutation({
      mutationFn: (taskId: string) => retryCaptureTask(taskId, projectId),
      onSuccess: invalidateAll,
    }),
  }
}
