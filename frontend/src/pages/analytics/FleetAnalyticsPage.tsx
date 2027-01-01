import { Banknote, Clock, Droplet, Gauge, PackageCheck, Route as RouteIcon, Timer, Truck as TruckIcon, Wrench } from 'lucide-react'
import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAuth } from '../../auth/context'
import { btnSecondary, inputClass } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/PageHeader'
import { SampleDataBanner } from '../../components/ui/SampleDataBanner'
import { StatCard } from '../../components/ui/StatCard'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useApi } from '../../hooks/useApi'
import { formatDate, formatDuration, formatNumber, humanize } from '../../lib/format'
import { toZonedInput } from '../../lib/time'
import type { Page, Truck } from '../../lib/types'
import { money } from '../care/types'

interface Totals {
  completed_deliveries: number
  on_time_pct: number | null
  utilisation_pct: number | null
  avg_turnaround_minutes: number | null
  distance_km: number
  fuel_cost: number | null
  maintenance_cost: number | null
  downtime_minutes: number
}

interface Analytics {
  start: string
  end: string
  previous_start: string
  previous_end: string
  costs_visible: boolean
  sample_data: boolean
  now: { fleet_size: number; available: number; in_transit: number; under_maintenance: number; pending_deliveries: number }
  totals: Totals
  previous: Totals
  bucket_days: number
  trend: { date: string; deliveries: number; late: number; fuel_cost: number | null; maintenance_cost: number | null }[]
  trucks: {
    truck_id: number
    truck: string
    deliveries: number
    on_time_pct: number | null
    utilisation_pct: number | null
    distance_km: number
    fuel_cost: number | null
    maintenance_cost: number | null
    downtime_minutes: number
  }[]
  causes: Record<string, number>
  previous_causes: Record<string, number>
}

const day = (offset: number) => toZonedInput(new Date(Date.now() - offset * 86_400_000)).slice(0, 10)
const pct = (v: number | null) => (v == null ? '—' : `${v}%`)

/** "▲ 3 vs previous"; nothing when either period has no value. */
function change(now: number | null, before: number | null, format: (v: number) => string = formatNumber) {
  if (now == null || before == null) return 'No comparison'
  const diff = now - before
  if (Math.abs(diff) < 0.05) return 'Same as previous period'
  return `${diff > 0 ? '▲' : '▼'} ${format(Math.abs(Math.round(diff * 10) / 10))} vs previous`
}

export function FleetAnalyticsPage() {
  const { hasRole } = useAuth()
  const trucks = useApi<Page<Truck>>('/trucks?limit=100')
  const [start, setStart] = useState(() => day(29))
  const [end, setEnd] = useState(() => day(0))
  const [truck, setTruck] = useState('')
  const query = new URLSearchParams({ start, end, ...(truck && { truck_id: truck }) }).toString()
  const valid = Boolean(start && end && start <= end)
  const data = useApi<Analytics>(valid ? `/fleet-analytics?${query}` : null)
  const d = data.data
  const canExport = hasRole('operations', 'fleet_manager', 'compliance')

  return (
    <>
      <PageHeader title="Fleet Analytics" description="Performance and cost, compared with the period just before."
        actions={canExport && valid && (
          <span className="flex gap-2">
            <a className={btnSecondary} href={`/api/fleet-analytics/export.csv?${query}`} download>Export CSV</a>
            <a className={btnSecondary} href={`/api/fleet-analytics/export.xlsx?${query}`} download>Export Excel</a>
          </span>
        )} />
      {d?.sample_data && <SampleDataBanner />}
      <div className="mb-3 flex flex-wrap gap-3">
        <label className="w-44 text-sm text-ink-muted">From
          <input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} className={inputClass} />
        </label>
        <label className="w-44 text-sm text-ink-muted">To
          <input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} className={inputClass} />
        </label>
        <label className="w-52 text-sm text-ink-muted">Truck
          <select value={truck} onChange={(e) => setTruck(e.target.value)} className={inputClass}>
            <option value="">All trucks</option>
            {trucks.data?.items.map((t) => <option key={t.id} value={t.id}>{t.registration}</option>)}
          </select>
        </label>
      </div>
      {!valid ? <EmptyState title="Choose a start date on or before the end date" /> : data.error && !d ? (
        <ErrorState message={data.error.message} onRetry={data.refetch} />
      ) : !d ? <LoadingState /> : (
        <Results d={d} />
      )}
    </>
  )
}

function Results({ d }: { d: Analytics }) {
  const t = d.totals
  const p = d.previous
  const causes = Object.entries(d.causes).sort((a, b) => b[1] - a[1])
  const label = (iso: string) => formatDate(iso).replace(/ \d{4}$/, '')
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Right now" />
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {([['Fleet size', d.now.fleet_size], ['Available', d.now.available], ['In transit', d.now.in_transit],
            ['Under maintenance', d.now.under_maintenance], ['Pending deliveries', d.now.pending_deliveries]] as const).map(([name, value]) => (
            <div key={name}><dt className="text-xs text-ink-muted">{name}</dt><dd className="text-2xl font-bold text-ink">{value}</dd></div>
          ))}
        </dl>
      </Card>
      <p className="text-sm text-ink-muted">
        {formatDate(d.start)} to {formatDate(d.end)}, compared with {formatDate(d.previous_start)} to {formatDate(d.previous_end)}
      </p>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={PackageCheck} tone="blue" label="Completed deliveries" value={String(t.completed_deliveries)} note={change(t.completed_deliveries, p.completed_deliveries)} />
        <StatCard icon={Timer} tone="green" label="On-time deliveries" value={pct(t.on_time_pct)} note={change(t.on_time_pct, p.on_time_pct, (v) => `${v} pts`)} />
        <StatCard icon={Gauge} tone="teal" label="Fleet utilisation" value={pct(t.utilisation_pct)} note={change(t.utilisation_pct, p.utilisation_pct, (v) => `${v} pts`)} />
        <StatCard icon={Clock} tone="amber" label="Loading turnaround" value={t.avg_turnaround_minutes == null ? '—' : formatDuration(Math.round(t.avg_turnaround_minutes))} note={change(t.avg_turnaround_minutes, p.avg_turnaround_minutes, (v) => `${v} min`)} />
        <StatCard icon={RouteIcon} tone="blue" label="Distance travelled" value={`${formatNumber(t.distance_km)} km`} note={change(t.distance_km, p.distance_km)} />
        {d.costs_visible && (
          <>
            <StatCard icon={Droplet} tone="teal" label="Fuel spend" value={money(t.fuel_cost ?? 0)} note={change(t.fuel_cost, p.fuel_cost, money)} />
            <StatCard icon={Banknote} tone="amber" label="Maintenance spend" value={money(t.maintenance_cost ?? 0)} note={change(t.maintenance_cost, p.maintenance_cost, money)} />
          </>
        )}
        <StatCard icon={Wrench} tone="red" label="Vehicle downtime" value={t.downtime_minutes ? formatDuration(t.downtime_minutes) : 'None'} note={change(t.downtime_minutes, p.downtime_minutes, (v) => formatDuration(v))} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Deliveries" subtitle={d.bucket_days === 1 ? 'Per day' : 'Per week, from the date shown'} />
          <div className="h-64" role="img" aria-label="Deliveries and late deliveries over time">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={d.trend}>
                <CartesianGrid vertical={false} stroke="#e2e8f0" />
                <XAxis dataKey="date" tickFormatter={label} tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={32} />
                <Tooltip labelFormatter={(v) => label(String(v))} />
                <Legend />
                <Bar dataKey="deliveries" name="Completed" fill="#0f6180" />
                <Bar dataKey="late" name="Of which late" fill="#dc2626" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        {d.costs_visible && (
          <Card>
            <CardHeader title="Spend" subtitle="Fuel and maintenance, KES" />
            <div className="h-64" role="img" aria-label="Fuel and maintenance spend over time">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={d.trend}>
                  <CartesianGrid vertical={false} stroke="#e2e8f0" />
                  <XAxis dataKey="date" tickFormatter={label} tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} width={64} />
                  <Tooltip labelFormatter={(v) => label(String(v))} formatter={(v) => money(Number(v))} />
                  <Legend />
                  <Bar dataKey="fuel_cost" name="Fuel" stackId="spend" fill="#0f6180" />
                  <Bar dataKey="maintenance_cost" name="Maintenance" stackId="spend" fill="#d97706" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
        )}
        <Card>
          <CardHeader title="Recurring delays" subtitle="Reported delay causes, most frequent first" />
          {causes.length === 0 ? <EmptyState title="No delays reported in this period" /> : (
            <ul className="divide-y divide-line text-sm">
              {causes.map(([cause, n]) => (
                <li key={cause} className="flex justify-between gap-2 py-2">
                  <span className="font-semibold text-ink">{humanize(cause)}</span>
                  <span className="text-ink">{n} <span className="text-ink-muted">(previously {d.previous_causes[cause] ?? 0})</span></span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <Card>
        <CardHeader title="By truck" subtitle="Utilisation is the share of days with a departure" />
        {d.trucks.length === 0 ? <EmptyState title="No trucks" /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm whitespace-nowrap">
              <thead className="text-xs text-ink-muted">
                <tr>{['Truck', 'Deliveries', 'On time', 'Utilisation', 'Distance', ...(d.costs_visible ? ['Fuel', 'Maintenance'] : []), 'Downtime'].map((h) => <th key={h} className="px-3 py-2 font-semibold"><span className="inline-flex items-center gap-1">{h === 'Truck' && <TruckIcon className="size-3.5" aria-hidden />}{h}</span></th>)}</tr>
              </thead>
              <tbody className="divide-y divide-line">
                {d.trucks.map((r) => (
                  <tr key={r.truck_id}>
                    <td className="px-3 py-2.5 font-semibold text-ink">{r.truck}</td>
                    <td className="px-3 py-2.5">{r.deliveries}</td>
                    <td className="px-3 py-2.5">{pct(r.on_time_pct)}</td>
                    <td className="px-3 py-2.5">{pct(r.utilisation_pct)}</td>
                    <td className="px-3 py-2.5">{formatNumber(r.distance_km)} km</td>
                    {d.costs_visible && <td className="px-3 py-2.5">{money(r.fuel_cost ?? 0)}</td>}
                    {d.costs_visible && <td className="px-3 py-2.5">{money(r.maintenance_cost ?? 0)}</td>}
                    <td className="px-3 py-2.5">{r.downtime_minutes ? formatDuration(r.downtime_minutes) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
