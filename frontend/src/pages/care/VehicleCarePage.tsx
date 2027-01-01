import { AlertTriangle, Banknote, CalendarClock, Wrench } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useAuth } from '../../auth/context'
import { btnPrimary, btnSecondary, btnSmallGhost, inputClass } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/PageHeader'
import { SampleDataBanner } from '../../components/ui/SampleDataBanner'
import { StatCard } from '../../components/ui/StatCard'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { formatDate, formatDateTime, formatDuration, formatNumber, humanize } from '../../lib/format'
import type { Meta, Page, Truck } from '../../lib/types'
import { CareForm, type FieldSpec } from './forms'
import { money, SERVICE_STATE, type CareOverview } from './types'

const FAULT_FIELDS: FieldSpec[] = [
  { name: 'severity', label: 'Severity', type: 'select', options: [['minor', 'Minor'], ['major', 'Major'], ['critical', 'Critical']] },
  { name: 'category', label: 'System', type: 'select', options: ['mechanical', 'electrical', 'hydraulic', 'pneumatic', 'lubrication', 'operational', 'other'].map((v) => [v, humanize(v)]) },
  { name: 'started_at', label: 'Failed at (EAT)', type: 'datetime-local' },
  { name: 'description', label: 'What is wrong', required: true },
  { name: 'vehicle_down', label: 'The truck cannot be used', type: 'checkbox' },
]
const PLAN_FIELDS: FieldSpec[] = [
  { name: 'title', label: 'Service', required: true, initial: 'Engine oil and filters' },
  { name: 'interval_km', label: 'Every (km)', type: 'number', min: 100, initial: '10000' },
  { name: 'interval_days', label: 'Or every (days)', type: 'number', min: 1, initial: '180' },
  { name: 'last_done_on', label: 'Last done on', type: 'date', required: true },
  { name: 'last_done_km', label: 'Odometer then (km)', type: 'number', min: 0, step: 0.1 },
]
const RECORD_FIELDS: FieldSpec[] = [
  { name: 'performed_on', label: 'Done on', type: 'date', required: true },
  { name: 'odometer_km', label: 'Odometer (km)', type: 'number', min: 0, step: 0.1 },
  { name: 'description', label: 'Work done', required: true },
  { name: 'vendor', label: 'Garage or supplier' },
  { name: 'cost', label: 'Cost (KES)', type: 'number', min: 0, step: 0.01, required: true },
]

type Dialog = { kind: 'fault' | 'plan' } | { kind: 'record'; planId?: number; truckId?: number } | null

function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-sm whitespace-nowrap">
        <thead className="text-xs text-ink-muted"><tr>{head.map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  )
}

export function VehicleCarePage() {
  const { hasRole } = useAuth()
  const toast = useToast()
  const meta = useApi<Meta>('/meta')
  const trucks = useApi<Page<Truck>>('/trucks?limit=100')
  const [params, setParams] = useSearchParams()
  const truckId = Number(params.get('truck')) || undefined
  const [days, setDays] = useState(90)
  const care = useApi<CareOverview>(`/vehicle-care/overview?days=${days}${truckId ? `&truck_id=${truckId}` : ''}`)
  const [dialog, setDialog] = useState<Dialog>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const canManage = hasRole('fleet_manager')

  if (!care.data) {
    return care.error ? <ErrorState message={care.error.message} onRetry={care.refetch} /> : <LoadingState />
  }
  const { services, faults, records, vehicles } = care.data
  const open = faults.filter((f) => !f.restored_at)
  const done = (text: string) => {
    setDialog(null)
    care.refetch()
    toast.success(text)
  }
  const stop = async (id: number) => {
    setProblem(null)
    try {
      await api(`/vehicle-care/plans/${id}/stop`, { method: 'POST' })
      done('Service plan stopped')
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : 'Something went wrong.')
    }
  }
  const list = trucks.data?.items ?? []

  return (
    <>
      <PageHeader title="Vehicle Maintenance" description="Service schedules, faults, downtime and cost."
        actions={
          <div className="flex flex-wrap gap-2">
            {hasRole('fleet_manager', 'operations') && <button type="button" className={btnPrimary} onClick={() => setDialog({ kind: 'fault' })}>Report fault</button>}
            {canManage && (
              <>
                <button type="button" className={btnSecondary} onClick={() => setDialog({ kind: 'record' })}>Record service</button>
                <button type="button" className={btnSecondary} onClick={() => setDialog({ kind: 'plan' })}>New service plan</button>
              </>
            )}
          </div>
        } />
      {meta.data?.sample_data && <SampleDataBanner />}
      {problem && <p role="alert" className="mb-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{problem}</p>}
      <div className="mb-3 flex flex-wrap gap-3">
        <label className="w-52 text-sm text-ink-muted">Truck
          <select value={truckId ?? ''} onChange={(e) => setParams(e.target.value ? { truck: e.target.value } : {})} className={inputClass}>
            <option value="">All trucks</option>
            {list.map((t) => <option key={t.id} value={t.id}>{t.registration}</option>)}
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
        <StatCard icon={AlertTriangle} tone="red" label="Services overdue" value={String(services.filter((s) => s.state === 'overdue').length)} />
        <StatCard icon={CalendarClock} tone="amber" label="Due soon" value={String(services.filter((s) => s.state === 'due_soon').length)} />
        <StatCard icon={Wrench} tone="blue" label="Open faults" value={String(open.length)} />
        <StatCard icon={Banknote} tone="teal" label="Maintenance cost" value={money(vehicles.reduce((n, v) => n + v.service_cost + v.parts_cost, 0))} />
      </div>
      <div className="space-y-4">
        <Card>
          <CardHeader title="Service schedule" />
          {services.length === 0 ? <EmptyState title="No service plans yet" /> : (
            <Table head={['Truck', 'Service', 'State', 'Distance / time', '']}>
              {services.map((s) => (
                <tr key={s.plan_id}>
                  <td className="px-3 py-2.5 font-semibold"><Link to={`/fleet/${s.truck.id}`} className="text-primary hover:underline">{s.truck.label}</Link></td>
                  <td className="px-3 py-2.5">{s.title}</td>
                  <td className="px-3 py-2.5"><StatusBadge status={s.state} tone={SERVICE_STATE[s.state].tone} label={SERVICE_STATE[s.state].label} /></td>
                  <td className="px-3 py-2.5">{s.summary}</td>
                  <td className="px-3 py-2.5 text-right">
                    {canManage && (
                      <>
                        <button type="button" className={btnSmallGhost} onClick={() => setDialog({ kind: 'record', planId: s.plan_id, truckId: s.truck.id })}>Mark done</button>{' '}
                        <button type="button" className={btnSmallGhost} onClick={() => stop(s.plan_id)}>Stop</button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        <Card>
          <CardHeader title="Faults and repairs" subtitle="Repairs are worked and closed in Maintenance Operations" />
          {faults.length === 0 ? <EmptyState title="No faults in this period" /> : (
            <ul className="divide-y divide-line text-sm">
              {faults.map((f) => (
                <li key={f.id} className="flex flex-wrap justify-between gap-2 py-2.5">
                  <div>
                    <p className="font-semibold text-ink">{f.truck.label} · {f.number} · {humanize(f.severity)}</p>
                    <p className="text-ink">{f.description}</p>
                    <p className="text-ink-muted">
                      {formatDateTime(f.started_at)}
                      {f.work_order && ` · ${f.work_order}: ${humanize(f.work_order_status!)}`}
                    </p>
                  </div>
                  <StatusBadge status={f.restored_at ? 'restored' : 'open'} tone={f.restored_at ? 'green' : 'red'}
                    label={f.restored_at ? 'Restored' : f.vehicle_down ? 'Truck down' : 'Open'} />
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card>
          <CardHeader title="Reliability and cost by truck" subtitle="MTBF: mean time between failures. MTTR: mean time to repair." />
          <Table head={['Truck', 'Faults', 'Downtime', 'MTBF', 'MTTR', 'Service cost', 'Parts cost']}>
            {vehicles.map((v) => (
              <tr key={v.truck.id}>
                <td className="px-3 py-2.5 font-semibold text-ink">{v.truck.label}</td>
                <td className="px-3 py-2.5">{v.faults}</td>
                <td className="px-3 py-2.5">{v.downtime_minutes ? formatDuration(v.downtime_minutes) : '—'}</td>
                <td className="px-3 py-2.5">{v.mtbf_hours == null ? '—' : `${formatNumber(v.mtbf_hours)} h`}</td>
                <td className="px-3 py-2.5">{v.mttr_minutes == null ? '—' : formatDuration(Math.round(v.mttr_minutes))}</td>
                <td className="px-3 py-2.5">{money(v.service_cost)}</td>
                <td className="px-3 py-2.5">{money(v.parts_cost)}</td>
              </tr>
            ))}
          </Table>
        </Card>
        <Card>
          <CardHeader title="Service records" subtitle="Latest 50 in this period" />
          {records.length === 0 ? <EmptyState title="No services recorded" /> : (
            <Table head={['Date', 'Truck', 'Work done', 'Garage', 'Odometer', 'Cost']}>
              {records.map((r) => (
                <tr key={r.id}>
                  <td className="px-3 py-2.5">{formatDate(r.performed_on)}</td>
                  <td className="px-3 py-2.5 font-semibold text-ink">{r.truck.label}</td>
                  <td className="px-3 py-2.5">{r.description}</td>
                  <td className="px-3 py-2.5">{r.vendor ?? '—'}</td>
                  <td className="px-3 py-2.5">{r.odometer_km == null ? '—' : `${formatNumber(r.odometer_km)} km`}</td>
                  <td className="px-3 py-2.5">{money(r.cost)}</td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
      {dialog?.kind === 'fault' && (
        <CareForm title="Report a fault" description="Logs a breakdown and a repair work order for the maintenance team."
          fields={FAULT_FIELDS} trucks={list} truckId={truckId} path="/vehicle-care/faults" submitLabel="Report fault"
          onClose={() => setDialog(null)} onSaved={() => done('Fault sent to maintenance')} />
      )}
      {dialog?.kind === 'plan' && (
        <CareForm title="New service plan" description="Due by distance or time, whichever comes first." fields={PLAN_FIELDS}
          trucks={list} truckId={truckId} path="/vehicle-care/plans" submitLabel="Save plan"
          onClose={() => setDialog(null)} onSaved={() => done('Service plan saved')} />
      )}
      {dialog?.kind === 'record' && (
        <CareForm title="Record service" fields={RECORD_FIELDS} trucks={list} truckId={dialog.truckId ?? truckId}
          extra={{ plan_id: dialog.planId ?? null }} path="/vehicle-care/records" submitLabel="Save record"
          onClose={() => setDialog(null)} onSaved={() => done('Service recorded')} />
      )}
    </>
  )
}
