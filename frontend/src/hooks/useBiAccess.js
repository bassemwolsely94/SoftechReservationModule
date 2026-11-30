import { useQuery } from '@tanstack/react-query'
import { biApi } from '../api/client'

/** The owner-BI access answer {can_open, can_manage_grants}, shared by the menu and /bi (same query key).
 *  The server refuses people without both locks; a refusal simply means no access. */
export default function useBiAccess(enabled = true) {
  return useQuery({
    queryKey: ['bi', 'access'], enabled, staleTime: 60000, retry: false,
    queryFn: () => biApi.access().then(r => r.data).catch(() => ({ can_open: false, can_manage_grants: false })),
  })
}
