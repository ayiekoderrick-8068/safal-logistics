import { ArrowLeft, Clock, PackageCheck, Route as RouteIcon, Timer } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { useAuth } from '../../auth/context'
import { btnPrimary, btnSecondary, btnSmallGhost, inputClass } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { Field, FormActions, FormError } from '../../components/ui/Form'
import { Modal } from '../../components/ui/Modal'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatCard } from '../../components/ui/StatCard'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { formatDate, formatDateTime, formatDuration, formatNumber, formatPercent, humanize } from '../../lib/format'
import { isValidZonedInput, toZonedInput, zonedInputToIso } from '../../lib/time'
import type { DriverAssignment } from '../../lib/types'
import { DriverFormModal } from '../fleet/DriverFormModal'
import { AVAILABILITY, driverState, type DriverProfile } from './types'

const message = (err: unknown) => (err instanceof ApiError ? err.message : 'Something went wrong.')
const SEVERITY_TONE = { low: 'slate', medium: 'amber', high: 'red' } as const

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-ink-muted">{label}</dt>
      <dd className="font-semibold break-words text-ink">{children}</dd>
    </div>
  )
}

function IncidentModal({ driverId, trips, onClose, onSaved }: { driverId: number; trips: DriverProfile['trips']; onClose: () => void; onSaved: () => void }) {
  const [values, setValues] = useState(() => ({ type: 'other', severity: 'low', at: toZonedInput(new Date()), trip: '', description: '' }))
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (key: keyof typeof values) => (e: { target: { value: string } }) => setValues((v) => ({ ...v, [key]: e.target.value }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!isValidZonedInput(values.at)) return setError('Enter when it happened.')
    setBusy(true)
    setError(null)
    try {
      await api(`/drivers/${driverId}/incidents`, {
        method: 'POST',
        body: JSON.stringify({
          type: values.type,
          severity: values.severity,
          occurred_at: zonedInputToIso(values.at),
          description: values.description,
          dispatch_id: values.trip ? Number(values.trip) : null,
        }),
      })
      onSaved()
    } catch (err) {
      setError(message(err))
      setBusy(false)
    }
  }

  return (
    <Modal title="Report incident" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <FormError message={error} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="incident-type" label="Type">
            <select id="incident-type" value={values.type} onChange={set('type')} className={inputClass}>
              {['accident', 'traffic_violation', 'cargo_damage', 'complaint', 'other'].map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
            </select>
          </Field>
          <Field id="incident-severity" label="Severity">
            <select id="incident-severity" value={values.severity} onChange={set('severity')} className={inputClass}>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </select>
          </Field>
        </div>
        <Field id="incident-at" label="Happened (EAT)">
          <input id="incident-at" type="datetime-local" required value={values.at} onChange={set('at')} className={inputClass} />
        </Field>
        <Field id="incident-trip" label="Trip (optional)">
          <select id="incident-trip" value={values.trip} onChange={set('trip')} className={inputClass}>
            <option value="">Not linked to a trip</option>
            {trips.map((t) => <option key={t.id} value={t.id}>{t.load_ref} · {t.route}</option>)}
          </select>
        </Field>
        <Field id="incident-description" label="What happened">
          <textarea id="incident-description" required minLength={5} maxLength={500} rows={3} value={values.description} onChange={set('description')} className={`${inputClass} h-auto py-2`} />
        </Field>
        <FormActions submitLabel="Save incident" submitting={busy} onCancel={onClose} />
      </form>
    </Modal>
  )
}

export function DriverProfilePage() {
  const id = Number(useParams().driverId)
  const { hasRole } = useAuth()
  const toast = useToast()
  const [days, setDays] = useState(90)
  const profile = useApi<DriverProfile>(`/drivers/${id}?days=${days}`)
  const history = useApi<DriverAssignment[]>(`/drivers/${id}/assignments`)
  const [dialog, setDialog] = useState<'edit' | 'incident' | null>(null)
  const [resolving, setResolving] = useState<{ id: number; text: string } | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  if (!profile.data) {
    return profile.error ? <ErrorState message={profile.error.message} onRetry={profile.refetch} /> : <LoadingState />
  }
  const { driver, performance: perf, trips, incidents } = profile.data
  const state = driverState(driver)

  const save = async (path: string, init: RequestInit, done: string) => {
    setProblem(null)
    try {
      await api(path, init)
      toast.success(done)
      setResolving(null)
      profile.refetch()
      history.refetch()
    } catch (err) {
      setProblem(message(err))
    }
  }
  const toggleActive = () => {
    const { full_name, licence_number, phone, email, licence_class, licence_expiry, emergency_contact_name, emergency_contact_phone } = driver
    const body = { full_name, licence_number, phone, email, licence_class, licence_expiry, emergency_contact_name, emergency_contact_phone, is_active: !driver.is_active }
    return save(`/drivers/${id}`, { method: 'PATCH', body: JSON.stringify(body) }, driver.is_active ? 'Driver deactivated' : 'Driver reactivated')
  }

  return (
    <>
      <Link to="/drivers" className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline">
        <ArrowLeft className="size-4" aria-hidden /> All drivers
      </Link>
      <PageHeader title={driver.full_name} description={driver.truck_registration ? `Assigned to ${driver.truck_registration}` : 'No truck assigned'}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={state.label} tone={state.tone} label={state.label} />
            {hasRole('fleet_manager', 'operations') && driver.is_active && (
              <label className="text-sm">
                <span className="sr-only">Availability</span>
                <select value={driver.availability} className={`${inputClass} w-auto`}
                  onChange={(e) => save(`/drivers/${id}/availability`, { method: 'POST', body: JSON.stringify({ availability: e.target.value }) }, 'Availability updated')}>
                  {Object.entries(AVAILABILITY).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
            )}
            {hasRole('fleet_manager') && (
              <>
                <button type="button" className={btnSecondary} onClick={() => setDialog('edit')}>Edit</button>
                <button type="button" className={btnSecondary} onClick={toggleActive}>{driver.is_active ? 'Deactivate' : 'Reactivate'}</button>
              </>
            )}
          </div>
        } />
      {problem && <p role="alert" className="mb-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{problem}</p>}
      <label className="mb-3 block text-sm text-ink-muted">
        Performance period{' '}
        <span className="ml-1 inline-block w-48">
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={inputClass}>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
          <option value={365}>Last 12 months</option>
        </select>
        </span>
      </label>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={PackageCheck} tone="blue" label="Deliveries" value={String(perf.trips)} />
        <StatCard icon={Timer} tone="green" label="On time" value={perf.on_time_rate == null ? '—' : formatPercent(perf.on_time_rate)} />
        <StatCard icon={Clock} tone="amber" label="Average lateness" value={perf.average_late_minutes == null ? '—' : formatDuration(perf.average_late_minutes)} />
        <StatCard icon={RouteIcon} tone="teal" label="Distance" value={`${formatNumber(perf.distance_km)} km`} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Contact and licence" />
          <dl className="grid gap-4 sm:grid-cols-2">
            <Fact label="Phone">{driver.phone ?? 'Not recorded'}</Fact>
            <Fact label="Email">{driver.email ?? 'Not recorded'}</Fact>
            <Fact label="Licence number">{driver.licence_number ?? 'Not recorded'}</Fact>
            <Fact label="Licence class">{driver.licence_class ?? 'Not recorded'}</Fact>
            <Fact label="Licence expiry">{driver.licence_expiry ? formatDate(driver.licence_expiry) : 'Not recorded'}</Fact>
            <Fact label="Emergency contact">
              {[driver.emergency_contact_name, driver.emergency_contact_phone].filter(Boolean).join(' · ') || 'Not recorded'}
            </Fact>
          </dl>
        </Card>
        <Card>
          <div className="flex items-start justify-between gap-2">
            <CardHeader title="Reported incidents" subtitle={`${perf.incidents} in this period`} />
            <button type="button" className={btnPrimary} onClick={() => setDialog('incident')}>Report incident</button>
          </div>
          {incidents.length === 0 ? <EmptyState title="No incidents reported" /> : (
            <ul className="divide-y divide-line text-sm">
              {incidents.map((i) => (
                <li key={i.id} className="py-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink">{humanize(i.type)}</span>
                    <StatusBadge status={i.severity} tone={SEVERITY_TONE[i.severity]} label={humanize(i.severity)} />
                    <span className="text-ink-muted">{formatDateTime(i.occurred_at)}</span>
                    {i.trip && <Link to={`/trips/${i.trip.id}`} className="font-semibold text-primary hover:underline">{i.trip.label}</Link>}
                  </div>
                  <p className="text-ink">{i.description}</p>
                  {i.resolved_at ? (
                    <p className="text-ink-muted">Resolved: {i.resolution}</p>
                  ) : resolving?.id === i.id ? (
                    <form className="mt-1 flex gap-2"
                      onSubmit={(e) => { e.preventDefault(); save(`/driver-incidents/${i.id}/resolve`, { method: 'POST', body: JSON.stringify({ resolution: resolving.text }) }, 'Incident resolved') }}>
                      <label className="sr-only" htmlFor={`resolve-${i.id}`}>Resolution</label>
                      <input id={`resolve-${i.id}`} required minLength={3} maxLength={500} value={resolving.text} placeholder="How was it resolved?"
                        onChange={(e) => setResolving({ id: i.id, text: e.target.value })} className={inputClass} />
                      <button type="submit" className={btnPrimary}>Save</button>
                    </form>
                  ) : (
                    <button type="button" className={btnSmallGhost} onClick={() => setResolving({ id: i.id, text: '' })}>Resolve</button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="Trip history" subtitle="Latest 50 in this period" />
          {trips.length === 0 ? <EmptyState title="No trips in this period" /> : (
            <div className="max-h-96 overflow-auto">
              <table className="w-full min-w-[640px] text-left text-sm whitespace-nowrap">
                <thead className="text-xs text-ink-muted">
                  <tr>{['Trip', 'Route', 'Truck', 'Departed', 'Arrived', 'Result'].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {trips.map((t) => (
                    <tr key={t.id}>
                      <td className="px-3 py-2.5"><Link to={`/trips/${t.id}`} className="font-semibold text-primary hover:underline">{t.load_ref}</Link></td>
                      <td className="px-3 py-2.5">{t.route}</td>
                      <td className="px-3 py-2.5">{t.truck}</td>
                      <td className="px-3 py-2.5">{formatDateTime(t.dispatched_at)}</td>
                      <td className="px-3 py-2.5">{t.actual_arrival_at ? formatDateTime(t.actual_arrival_at) : 'Under way'}</td>
                      <td className={`px-3 py-2.5 ${t.is_late ? 'font-semibold text-red-600' : 'text-ink'}`}>
                        {t.is_late ? `${formatDuration(t.late_minutes)} late` : t.actual_arrival_at ? 'On time' : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="Truck assignments" />
          {!history.data ? (history.error ? <ErrorState message={history.error.message} onRetry={history.refetch} /> : <LoadingState />)
            : history.data.length === 0 ? <EmptyState title="Never assigned to a truck" /> : (
              <ul className="divide-y divide-line text-sm">
                {history.data.slice(0, 10).map((a) => (
                  <li key={a.id} className="flex flex-wrap justify-between gap-2 py-2">
                    <span className="font-semibold text-ink">{a.truck.label}</span>
                    <span className="text-ink-muted">{formatDateTime(a.assigned_at)} → {a.released_at ? formatDateTime(a.released_at) : 'present'}</span>
                  </li>
                ))}
              </ul>
            )}
        </Card>
      </div>
      {dialog === 'edit' && (
        <DriverFormModal driver={driver} onClose={() => setDialog(null)}
          onSaved={() => { setDialog(null); profile.refetch(); toast.success('Driver updated') }} />
      )}
      {dialog === 'incident' && (
        <IncidentModal driverId={id} trips={trips} onClose={() => setDialog(null)}
          onSaved={() => { setDialog(null); profile.refetch(); toast.success('Incident recorded') }} />
      )}
    </>
  )
}
