import { Banknote, Droplet, Gauge, Route as RouteIcon } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAuth } from '../../auth/context'
import { btnPrimary, btnSmallGhost, inputClass } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/PageHeader'
import { SampleDataBanner } from '../../components/ui/SampleDataBanner'
import { StatCard } from '../../components/ui/StatCard'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { formatDateTime, formatNumber } from '../../lib/format'
import type { Meta, Page, Truck } from '../../lib/types'
import { CareForm, type FieldSpec } from './forms'
import { money, type FuelOverview } from './types'

const FUEL_FIELDS: FieldSpec[] = [
  { name: 'filled_at', label: 'Filled at (EAT)', type: 'datetime-local' },
  { name: 'odometer_km', label: 'Odometer (km)', type: 'number', min: 0, step: 0.1, required: true },
  { name: 'litres', label: 'Litres', type: 'number', min: 0.01, step: 0.01, required: true },
  { name: 'total_cost', label: 'Total cost (KES)', type: 'number', min: 0, step: 0.01, required: true },
  { name: 'station', label: 'Station' },
  { name: 'notes', label: 'Notes' },
  { name: 'full_tank', label: 'Filled to a full tank (needed to measure consumption)', type: 'checkbox' },
]

function Chart({ title, data, x, y, unit }: { title: string; data: object[]; x: string; y: string; unit: string }) {
  return (
    <Card>
      <CardHeader title={title} />
      {data.length === 0 ? <EmptyState title="Not enough fills to show" /> : (
        <div className="h-64" role="img" aria-label={`${title} bar chart`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ left: 8, right: 8 }}>
              <CartesianGrid vertical={false} stroke="#e2e8f0" />
              <XAxis dataKey={x} tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} width={56} />
              <Tooltip formatter={(v) => [`${formatNumber(Number(v))} ${unit}`, title]} />
              <Bar dataKey={y} fill="#0f6180" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  )
}

export function FuelPage() {
  const { hasRole } = useAuth()
  const toast = useToast()
  const meta = useApi<Meta>('/meta')
  const trucks = useApi<Page<Truck>>('/trucks?limit=100')
  const [params, setParams] = useSearchParams()
  const truckId = Number(params.get('truck')) || undefined
  const [days, setDays] = useState(90)
  const fuel = useApi<FuelOverview>(`/fuel?days=${days}${truckId ? `&truck_id=${truckId}` : ''}`)
  const [adding, setAdding] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  if (!fuel.data) {
    return fuel.error ? <ErrorState message={fuel.error.message} onRetry={fuel.refetch} /> : <LoadingState />
  }
  const d = fuel.data
  const remove = async (id: number) => {
    if (!window.confirm('Delete this fuel record?')) return
    setProblem(null)
    try {
      await api(`/fuel/${id}`, { method: 'DELETE' })
      toast.success('Fuel record deleted')
      fuel.refetch()
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : 'Something went wrong.')
    }
  }

  return (
    <>
      <PageHeader title="Fuel Monitoring" description="Purchases and consumption, measured between full-tank fills."
        actions={hasRole('fleet_manager', 'operations') && (
          <button type="button" className={btnPrimary} onClick={() => setAdding(true)}>Record fuel</button>
        )} />
      {meta.data?.sample_data && <SampleDataBanner />}
      {problem && <p role="alert" className="mb-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{problem}</p>}
      <div className="mb-3 flex flex-wrap gap-3">
        <label className="w-52 text-sm text-ink-muted">Truck
          <select value={truckId ?? ''} onChange={(e) => setParams(e.target.value ? { truck: e.target.value } : {})} className={inputClass}>
            <option value="">All trucks</option>
            {trucks.data?.items.map((t) => <option key={t.id} value={t.id}>{t.registration}</option>)}
          </select>
        </label>
        <label className="w-52 text-sm text-ink-muted">Period
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={inputClass}>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
            <option value={365}>Last 12 months</option>
          </select>
        </label>
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Droplet} tone="blue" label="Litres bought" value={formatNumber(d.litres)} />
        <StatCard icon={Banknote} tone="teal" label="Fuel spend" value={money(d.cost)} />
        <StatCard icon={Gauge} tone="green" label="Km per litre" value={d.km_per_litre == null ? '—' : String(d.km_per_litre)} />
        <StatCard icon={RouteIcon} tone="amber" label="Fuel cost per km" value={d.cost_per_km == null ? '—' : `KES ${d.cost_per_km}`} />
      </div>
      <div className="mb-4 grid gap-4 xl:grid-cols-2">
        <Chart title="Km per litre by truck" unit="km/l" x="truck" y="value"
          data={d.vehicles.filter((v) => v.km_per_litre != null).map((v) => ({ truck: v.truck.label, value: v.km_per_litre }))} />
        <Chart title="Fuel spend by month" unit="KES" x="month" y="cost" data={d.months} />
      </div>
      <Card>
        <CardHeader title="Fuel records" subtitle="“Unusual” means at least 25% below the truck’s own typical km per litre" />
        {d.records.length === 0 ? <EmptyState title="No fuel recorded in this period" /> : (
          <div className="max-h-[32rem] overflow-auto">
            <table className="w-full min-w-[760px] text-left text-sm whitespace-nowrap">
              <thead className="text-xs text-ink-muted">
                <tr>{['Filled', 'Truck', 'Driver', 'Litres', 'Cost', 'Odometer', 'Km/l', ''].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-line">
                {d.records.map((r) => (
                  <tr key={r.id} className={r.unusual ? 'bg-red-50' : undefined}>
                    <td className="px-3 py-2.5">{formatDateTime(r.filled_at)}</td>
                    <td className="px-3 py-2.5 font-semibold text-ink">{r.truck.label}</td>
                    <td className="px-3 py-2.5">{r.driver_name ?? '—'}</td>
                    <td className="px-3 py-2.5">{formatNumber(r.litres)}{!r.full_tank && ' (part)'}</td>
                    <td className="px-3 py-2.5">{money(r.total_cost)}</td>
                    <td className="px-3 py-2.5">{formatNumber(r.odometer_km)} km</td>
                    <td className="px-3 py-2.5">
                      {r.km_per_litre ?? '—'}
                      {r.unusual && <span className="ml-1 font-semibold text-red-600">Unusual</span>}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      {hasRole('fleet_manager') && <button type="button" className={btnSmallGhost} onClick={() => remove(r.id)}>Delete</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {adding && (
        <CareForm title="Record fuel" fields={FUEL_FIELDS} trucks={trucks.data?.items ?? []} truckId={truckId} path="/fuel"
          submitLabel="Save fill" onClose={() => setAdding(false)}
          onSaved={() => { setAdding(false); fuel.refetch(); toast.success('Fuel recorded') }} />
      )}
    </>
  )
}
