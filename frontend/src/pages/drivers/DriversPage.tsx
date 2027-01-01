import { Search, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../../auth/context'
import { btnPrimary, inputClass } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/PageHeader'
import { SampleDataBanner } from '../../components/ui/SampleDataBanner'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { formatDate, formatNumber, formatPercent } from '../../lib/format'
import type { Driver, Meta } from '../../lib/types'
import { DriverFormModal } from '../fleet/DriverFormModal'
import { driverState, type Performance } from './types'

type Row = Performance & { driver: { id: number; label: string } }

export function DriversPage() {
  const { hasRole } = useAuth()
  const personnel = hasRole('operations', 'fleet_manager', 'compliance')
  const toast = useToast()
  const meta = useApi<Meta>('/meta')
  const drivers = useApi<Driver[]>('/drivers')
  const [days, setDays] = useState(90)
  const performance = useApi<Row[]>(personnel ? `/drivers/performance?days=${days}` : null)
  const [query, setQuery] = useState('')
  const [adding, setAdding] = useState(false)

  if (!drivers.data) {
    return drivers.error ? <ErrorState message={drivers.error.message} onRetry={drivers.refetch} /> : <LoadingState />
  }
  const shown = drivers.data.filter((d) =>
    `${d.full_name} ${d.truck_registration ?? ''}`.toLowerCase().includes(query.trim().toLowerCase()),
  )

  return (
    <>
      <PageHeader title="Drivers" description="Profiles, availability and delivery performance."
        actions={hasRole('fleet_manager') && (
          <button type="button" className={btnPrimary} onClick={() => setAdding(true)}>
            <UserPlus className="size-4" aria-hidden /> Add driver
          </button>
        )} />
      {meta.data?.sample_data && <SampleDataBanner />}
      <div className="space-y-4">
        <Card>
          <CardHeader title="Driver list" />
          <label className="relative mb-3 block max-w-md">
            <span className="sr-only">Search drivers</span>
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted" aria-hidden />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Name or truck" className={`${inputClass} pl-9`} />
          </label>
          {shown.length === 0 ? (
            <EmptyState title="No drivers found" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-sm whitespace-nowrap">
                <thead className="text-xs text-ink-muted">
                  <tr>{['Driver', 'Now', 'Truck', 'Licence expiry'].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {shown.map((d) => {
                    const state = driverState(d)
                    return (
                      <tr key={d.id}>
                        <td className="px-3 py-2.5 font-semibold">
                          {personnel ? <Link to={`/drivers/${d.id}`} className="text-primary hover:underline">{d.full_name}</Link> : d.full_name}
                        </td>
                        <td className="px-3 py-2.5"><StatusBadge status={state.label} tone={state.tone} label={state.label} /></td>
                        <td className="px-3 py-2.5 text-ink">{d.truck_registration ?? '—'}</td>
                        <td className="px-3 py-2.5 text-ink">{d.licence_expiry ? formatDate(d.licence_expiry) : personnel ? 'Not recorded' : 'Restricted'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        {personnel && (
          <Card>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <CardHeader title="Delivery performance" subtitle="Delivered trips. A late arrival is not necessarily the driver’s fault." />
              <label className="text-sm text-ink-muted">
                Period{' '}
                <span className="ml-1 inline-block w-48">
                <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={inputClass}>
                  <option value={30}>Last 30 days</option>
                  <option value={90}>Last 90 days</option>
                  <option value={365}>Last 12 months</option>
                </select>
                </span>
              </label>
            </div>
            {!performance.data ? (
              performance.error ? <ErrorState message={performance.error.message} onRetry={performance.refetch} /> : <LoadingState />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm whitespace-nowrap">
                  <thead className="text-xs text-ink-muted">
                    <tr>{['Driver', 'Deliveries', 'On time', 'Avg. lateness', 'Distance', 'Incidents'].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {performance.data.map((r) => (
                      <tr key={r.driver.id}>
                        <td className="px-3 py-2.5 font-semibold text-ink">{r.driver.label}</td>
                        <td className="px-3 py-2.5">{r.trips}</td>
                        <td className="px-3 py-2.5">
                          {r.on_time_rate == null ? 'No deliveries' : (
                            <span className="flex items-center gap-2">
                              <span className="h-2 w-24 overflow-hidden rounded-full bg-slate-100" aria-hidden>
                                <span className="block h-full bg-primary" style={{ width: `${r.on_time_rate}%` }} />
                              </span>
                              {formatPercent(r.on_time_rate)}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2.5">{r.average_late_minutes == null ? '—' : `${r.average_late_minutes} min`}</td>
                        <td className="px-3 py-2.5">{formatNumber(r.distance_km)} km</td>
                        <td className="px-3 py-2.5">{r.incidents}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}
      </div>
      {adding && (
        <DriverFormModal onClose={() => setAdding(false)}
          onSaved={(d) => { setAdding(false); drivers.refetch(); performance.refetch(); toast.success(`Driver ${d.full_name} added`) }} />
      )}
    </>
  )
}
