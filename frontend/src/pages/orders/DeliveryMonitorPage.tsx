import { AlertTriangle, Clock, PackageCheck, Truck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../../auth/context'
import { btnSmallGhost, btnSmallPrimary } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { FilterSelect } from '../../components/ui/FilterSelect'
import { PageHeader } from '../../components/ui/PageHeader'
import { SampleDataBanner } from '../../components/ui/SampleDataBanner'
import { StatCard } from '../../components/ui/StatCard'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { formatDateTime, formatDuration, humanize } from '../../lib/format'
import type { Dispatch, Meta, Ref } from '../../lib/types'
import { DeliverModal, FlagDelayModal } from '../dispatch/DispatchModals'

interface ActiveDelivery {
  id: number
  load_ref: string
  order_number: string | null
  customer: string | null
  truck: Ref
  driver: Ref | null
  route: string
  dispatched_at: string
  expected_arrival_at: string
  confirmed_in_transit: boolean
  state: 'late' | 'due_soon' | 'on_time'
  late_minutes: number
  open_delays: number
  last_position_at: string | null
}

interface Monitor {
  active: ActiveDelivery[]
  at_risk: { id: number; number: string; customer: string; stage: string; required_by: string; reason: string }[]
  delivered_today: number
  on_time_today: number
}

const STATE = {
  late: { label: 'Late', tone: 'red' },
  due_soon: { label: 'Due within 1 h', tone: 'amber' },
  on_time: { label: 'On schedule', tone: 'green' },
} as const

export function DeliveryMonitorPage() {
  const { hasRole } = useAuth()
  const canWrite = hasRole('operations')
  const seesLocation = hasRole('operations', 'fleet_manager', 'compliance')
  const toast = useToast()
  const meta = useApi<Meta>('/meta')
  const monitor = useApi<Monitor>('/deliveries/monitor')
  const [filter, setFilter] = useState('')
  const [dialog, setDialog] = useState<{ kind: 'deliver' | 'delay'; dispatch: Dispatch } | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const { refetch } = monitor

  useEffect(() => {
    const timer = setInterval(refetch, 30_000)
    return () => clearInterval(timer)
  }, [refetch])

  const open = async (kind: 'deliver' | 'delay', id: number) => {
    setProblem(null)
    try {
      setDialog({ kind, dispatch: await api<Dispatch>(`/dispatches/${id}`) })
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : 'Something went wrong.')
    }
  }
  const done = (text: string) => {
    setDialog(null)
    refetch()
    toast.success(text)
  }

  if (!monitor.data) {
    return monitor.error ? <ErrorState message={monitor.error.message} onRetry={refetch} /> : <LoadingState />
  }
  const { active, at_risk, delivered_today, on_time_today } = monitor.data
  const shown = active.filter((a) => !filter || a.state === filter)

  return (
    <>
      <PageHeader title="Delivery Monitor" description="Open trips against their expected arrival. Refreshes every 30 seconds." />
      {meta.data?.sample_data && <SampleDataBanner />}
      {(problem || monitor.error) && (
        <p role="alert" className="mb-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{problem ?? monitor.error?.message}</p>
      )}
      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Truck} tone="blue" label="Open trips" value={String(active.length)} />
        <StatCard icon={Clock} tone="red" label="Running late" value={String(active.filter((a) => a.state === 'late').length)} />
        <StatCard icon={AlertTriangle} tone="amber" label="Orders at risk" value={String(at_risk.length)} />
        <StatCard icon={PackageCheck} tone="green" label="Delivered on time today" value={`${on_time_today} of ${delivered_today}`} />
      </div>
      <div className="space-y-4">
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <CardHeader title="Open trips" />
            <FilterSelect label="Show" value={filter} onChange={setFilter}
              options={[{ value: '', label: 'All trips' }, ...Object.entries(STATE).map(([value, s]) => ({ value, label: s.label }))]} />
          </div>
          {shown.length === 0 ? <EmptyState title={active.length ? 'No trips match' : 'No trips under way'} /> : (
            <ul className="divide-y divide-line">
              {shown.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2">
                      <Link to={`/trips/${a.id}`} className="font-bold text-primary hover:underline">{a.load_ref}</Link>
                      <StatusBadge status={a.state} tone={STATE[a.state].tone} label={STATE[a.state].label} />
                      {!a.confirmed_in_transit && <span className="text-xs text-ink-muted">departure not yet confirmed</span>}
                    </p>
                    <p className="font-semibold text-ink">{a.route}{a.customer && ` · ${a.customer} (${a.order_number})`}</p>
                    <p className="text-ink-muted">
                      {a.truck.label} · {a.driver?.label ?? 'Driver not recorded'} · ETA {formatDateTime(a.expected_arrival_at)}
                      {a.state === 'late' && <span className="font-semibold text-red-600"> · {formatDuration(a.late_minutes)} late</span>}
                    </p>
                    <p className="text-ink-muted">
                      {a.open_delays > 0 && `${a.open_delays} open delay report(s). `}
                      {seesLocation && (a.last_position_at ? `Last position ${formatDateTime(a.last_position_at)}` : 'No position reported')}
                    </p>
                  </div>
                  {canWrite && (
                    <div className="flex gap-1.5">
                      <button type="button" className={btnSmallGhost} onClick={() => open('delay', a.id)}>Report delay</button>
                      <button type="button" className={btnSmallPrimary} onClick={() => open('deliver', a.id)}>Deliver</button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card>
          <CardHeader title="Orders at risk" subtitle="Rules on deadlines and travel time, not a prediction" />
          {at_risk.length === 0 ? <EmptyState title="No orders at risk" /> : (
            <ul className="divide-y divide-line text-sm">
              {at_risk.map((o) => (
                <li key={o.id} className="flex flex-wrap justify-between gap-2 py-2.5">
                  <div>
                    <p className="font-semibold text-ink">{o.number} · {o.customer}</p>
                    <p className="text-red-600">{o.reason}</p>
                  </div>
                  <p className="text-ink-muted">{humanize(o.stage)} · due {formatDateTime(o.required_by)}</p>
                </li>
              ))}
            </ul>
          )}
          <Link to="/dispatch-board" className="mt-2 inline-block text-sm font-semibold text-primary hover:underline">Open Order Board →</Link>
        </Card>
      </div>
      {dialog?.kind === 'deliver' && (
        <DeliverModal dispatch={dialog.dispatch} graceMinutes={meta.data?.delay_grace_minutes ?? 15} onClose={() => setDialog(null)}
          onSaved={(d) => done(`${d.load_ref} delivered`)} />
      )}
      {dialog?.kind === 'delay' && (
        <FlagDelayModal dispatch={dialog.dispatch} onClose={() => setDialog(null)} onSaved={(d) => done(`Delay reported for ${d.load_ref}`)} />
      )}
    </>
  )
}
