/**
 * BiPage.jsx — ذكاء الأعمال (owner BI, /bi)
 *
 * Eight tabs kept in the URL (?tab=): الفعلي · الديون والنقدية · الخطط · القوائم الرسمية · مصروفات خارج سوفتيك · المطابقة · الفروع ·
 * الصلاحيات (only for those who manage grants). Access is two locks on the server (role + a named grant);
 * GET /api/bi/access/ answers 200 with {can_open, can_manage_grants} or refuses — the page shows the
 * no-access message then. No modals; edits are inline. The backend owns every figure and rule.
 */
import { lazy, Suspense } from 'react'
import { useSearchParams } from 'react-router-dom'
import useBiAccess from '../hooks/useBiAccess'
import useHelpTab from '../help/useHelpTab'
import { NoAccess } from '../components/bi/shared'

const ActualsTab = lazy(() => import('../components/bi/ActualsTab'))
const DebtCashTab = lazy(() => import('../components/bi/DebtCashTab'))
const PlansTab = lazy(() => import('../components/bi/PlansTab'))
const OfficialTab = lazy(() => import('../components/bi/OfficialTab'))
const TopUpsTab = lazy(() => import('../components/bi/TopUpsTab'))
const ReconTab = lazy(() => import('../components/bi/ReconTab'))
const BranchesTab = lazy(() => import('../components/bi/BranchesTab'))
const AccessTab = lazy(() => import('../components/bi/AccessTab'))

const TABS = [
  { key: 'actuals', label: 'الفعلي', Comp: ActualsTab },
  { key: 'debt', label: 'الديون والنقدية', Comp: DebtCashTab },
  { key: 'plans', label: 'الخطط', Comp: PlansTab },
  { key: 'official', label: 'القوائم الرسمية', Comp: OfficialTab },
  { key: 'topups', label: 'مصروفات خارج سوفتيك', Comp: TopUpsTab },
  { key: 'recon', label: 'المطابقة', Comp: ReconTab },
  { key: 'branches', label: 'الفروع', Comp: BranchesTab },
  { key: 'access', label: 'الصلاحيات', Comp: AccessTab, needsGrants: true },
]

export default function BiPage() {
  const [params, setParams] = useSearchParams()
  const access = useBiAccess()
  const tabs = TABS.filter(t => !t.needsGrants || access.data?.can_manage_grants)
  const tab = tabs.find(t => t.key === params.get('tab'))?.key || 'actuals'
  useHelpTab(tab)

  if (access.isLoading) return <div className="p-6 text-sm text-gray-500" dir="rtl">جارٍ التحميل…</div>
  if (!access.data?.can_open) return <NoAccess />
  const Active = tabs.find(t => t.key === tab).Comp

  return (
    <div className="flex flex-col h-full bg-gray-50" dir="rtl">
      <div className="bg-white border-b border-gray-200 px-6 py-4 shrink-0">
        <div className="flex items-center gap-3 mb-4">
          <span className="text-2xl">🧭</span>
          <div>
            <h1 className="text-xl font-bold text-gray-900">ذكاء الأعمال</h1>
            <p className="text-sm text-gray-500">الأرقام الفعلية للشركة والفروع، والقوائم الرسمية، والمطابقة بينهما</p>
          </div>
        </div>
        <div data-tour="bi-main-tabs" className="flex flex-wrap gap-1">
          {tabs.map(t => (
            <button key={t.key} onClick={() => setParams({ tab: t.key })}
              className={`px-4 py-2 text-sm font-medium rounded-lg transition-colors ${tab === t.key
                ? 'bg-brand-600 text-white' : 'text-gray-500 hover:text-gray-700 hover:bg-gray-100'}`}>
              {t.label}
            </button>
          ))}
        </div>
      </div>
      <div className="flex-1 overflow-auto p-6">
        <Suspense fallback={<div className="text-sm text-gray-500">جارٍ التحميل…</div>}>
          <Active />
        </Suspense>
      </div>
    </div>
  )
}
