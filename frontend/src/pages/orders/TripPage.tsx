import { ArrowLeft } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { useAuth } from '../../auth/context'
import { btnPrimary, inputClass } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { FormError } from '../../components/ui/Form'
import { PageHeader } from '../../components/ui/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { formatDateTime, formatDuration, formatNumber } from '../../lib/format'
import { SOURCE_LABEL, type Position } from '../command/types'
import { STAGES, type Trip } from './types'

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-ink-muted">{label}</dt>
      <dd className="font-semibold text-ink">{children}</dd>
    </div>
  )
}

export function TripPage() {
  const id = Number(useParams().dispatchId)
  const { hasRole } = useAuth()
  const canViewRoute = hasRole('operations', 'fleet_manager', 'compliance')
  const trip = useApi<Trip>(`/dispatches/${id}/trip`)
  const t = trip.data
  // Positions reported by the truck between departure and arrival (last 31 days at most).
  const positions = useApi<Position[]>(canViewRoute && t ? `/trucks/${t.truck.id}/positions?hours=744` : null)
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  if (trip.error && !t) return <ErrorState message={trip.error.message} onRetry={trip.refetch} />
  if (!t) return <LoadingState />

  const end = t.actual_arrival_at ? Date.parse(t.actual_arrival_at) : Number.POSITIVE_INFINITY
  const route = (positions.data ?? []).filter((p) => {
    const at = Date.parse(p.recorded_at)
    return at >= Date.parse(t.dispatched_at) && at <= end
  })

  const addNote = async (e: FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      await api(`/dispatches/${id}/notes`, { method: 'POST', body: JSON.stringify({ body: note }) })
      setNote('')
      trip.refetch()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the note.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <Link to="/dispatch-board" className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline">
        <ArrowLeft className="size-4" aria-hidden /> Order board
      </Link>
      <PageHeader title={`Trip ${t.load_ref}`} description={`${t.route.label}${t.customer ? ` · ${t.customer}` : ''}`}
        actions={<StatusBadge status={t.stage} label={STAGES.find((s) => s.value === t.stage)?.label} />} />
      {t.is_late && (
        <p role="note" className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm font-semibold text-red-700">
          {t.actual_arrival_at ? 'Delivered' : 'Running'} {formatDuration(t.late_minutes)} late.
        </p>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Details" />
          <dl className="grid grid-cols-2 gap-4">
            <Fact label="Truck"><Link to={`/fleet/${t.truck.id}`} className="text-primary hover:underline">{t.truck.label}</Link></Fact>
            <Fact label="Driver">{t.driver_name ?? 'Unassigned'}</Fact>
            <Fact label="Departed">{formatDateTime(t.dispatched_at)}</Fact>
            <Fact label="Expected arrival">{formatDateTime(t.expected_arrival_at)}</Fact>
            <Fact label="Actual arrival">{t.actual_arrival_at ? formatDateTime(t.actual_arrival_at) : 'Not yet'}</Fact>
            <Fact label="Order">{t.order?.label ?? 'None'}</Fact>
            <Fact label="Route distance">{formatNumber(t.planned_distance_km)} km</Fact>
            <Fact label="Distance travelled">
              {t.travelled_distance_km != null ? `${formatNumber(t.travelled_distance_km)} km (odometer)` : 'Needs both odometer readings'}
            </Fact>
            <Fact label="Delivery confirmation">{t.received_by ? `Received by ${t.received_by}` : 'Not recorded'}</Fact>
          </dl>
          {t.notes && <p className="mt-3 text-sm text-ink">{t.notes}</p>}
        </Card>
        <Card>
          <CardHeader title="Timeline" />
          <ol className="border-l-2 border-line pl-4">
            {t.timeline.map((e, i) => (
              <li key={`${e.at}-${i}`} className="relative pb-4 last:pb-0">
                <span className={`absolute top-1.5 -left-[23px] size-3 rounded-full border-2 border-white ${e.kind === 'delay' ? 'bg-red-500' : 'bg-primary'}`} aria-hidden />
                <p className="text-sm font-semibold text-ink">{e.label}</p>
                <p className="text-xs text-ink-muted">{formatDateTime(e.at)}</p>
                {e.detail && <p className="text-sm text-ink">{e.detail}</p>}
              </li>
            ))}
          </ol>
          {hasRole('operations') && (
            <form onSubmit={addNote} className="mt-4 space-y-2">
              <FormError message={error} />
              <div className="flex gap-2">
                <label htmlFor="trip-note" className="sr-only">Trip note</label>
                <input id="trip-note" required minLength={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)}
                  placeholder="Add a trip note" className={inputClass} />
                <button type="submit" disabled={saving} className={btnPrimary}>Add</button>
              </div>
            </form>
          )}
        </Card>
        {canViewRoute && (
          <Card className="xl:col-span-2">
            <CardHeader title="Route history" subtitle="Positions recorded during this trip" />
            {positions.error && !positions.data ? (
              <ErrorState message={positions.error.message} onRetry={positions.refetch} />
            ) : !positions.data ? (
              <LoadingState />
            ) : route.length === 0 ? (
              <EmptyState title="No positions recorded for this trip" />
            ) : (
              <ul className="max-h-72 divide-y divide-line overflow-y-auto text-sm">
                {route.map((p) => (
                  <li key={`${p.recorded_at}-${p.source}`} className="flex flex-wrap justify-between gap-2 py-2">
                    <span className="font-semibold text-ink">{formatDateTime(p.recorded_at)}</span>
                    <span className="text-ink">{p.latitude.toFixed(4)}, {p.longitude.toFixed(4)}</span>
                    <span className="text-ink-muted">{SOURCE_LABEL[p.source]}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        )}
      </div>
    </>
  )
}
