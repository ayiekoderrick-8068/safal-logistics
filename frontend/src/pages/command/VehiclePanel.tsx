import { History, MapPin } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { btnSecondary } from '../../components/ui/buttons'
import { Card } from '../../components/ui/Card'
import { formatDateTime, humanize } from '../../lib/format'
import { SOURCE_LABEL, statusInfo, type MapVehicle } from './types'

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b border-line py-2 text-sm last:border-0">
      <dt className="text-ink-muted">{label}</dt>
      <dd className="text-right font-medium text-ink">{children}</dd>
    </div>
  )
}

export function VehiclePanel({
  vehicle: v,
  canViewHistory,
  canRecord,
  historyNote,
  showHistory,
  onToggleHistory,
  onRecord,
}: {
  vehicle: MapVehicle
  canViewHistory: boolean
  canRecord: boolean
  historyNote: string | null
  showHistory: boolean
  onToggleHistory: () => void
  onRecord: () => void
}) {
  const status = statusInfo(v.map_status)
  const p = v.position
  return (
    <Card>
      <div className="mb-2 flex items-center justify-between gap-3">
        <h2 className="text-xl font-bold text-ink">{v.registration}</h2>
        <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink">
          <span className="size-2.5 rounded-full" style={{ background: status.color }} aria-hidden />
          {status.label}
        </span>
      </div>
      <dl>
        <Row label="Vehicle">{[v.make, v.model].filter(Boolean).join(' ') || 'Make not recorded'}</Row>
        <Row label="Category">{v.category ? humanize(v.category) : 'Not recorded'}</Row>
        <Row label="Capacity">{v.capacity_tonnes} t</Row>
        <Row label="Driver">{v.driver_name ?? 'Unassigned'}</Row>
        <Row label="Current trip">{v.trip ? `${v.trip.load_ref}: ${v.trip.origin} → ${v.trip.destination}` : 'None'}</Row>
        {v.trip && (
          <Row label="Expected arrival">
            {formatDateTime(v.trip.expected_arrival_at)}
            {v.trip.is_delayed && <span className="ml-1.5 font-semibold text-red-600">Delayed</span>}
          </Row>
        )}
        <Row label="Position source">{p ? SOURCE_LABEL[p.source] : 'No position recorded'}</Row>
        {p && (
          <>
            <Row label="Recorded">
              {formatDateTime(p.recorded_at)}
              {v.stale && <span className="ml-1.5 font-semibold text-amber-700">Out of date</span>}
            </Row>
            <Row label="Coordinates">{p.latitude.toFixed(4)}, {p.longitude.toFixed(4)}</Row>
            {p.speed_kmh != null && <Row label="Speed">{Math.round(p.speed_kmh)} km/h</Row>}
          </>
        )}
      </dl>
      {showHistory && historyNote && <p role="status" className="mt-2 text-xs text-ink-muted">{historyNote}</p>}
      <div className="mt-4 grid gap-2">
        {canViewHistory && (
          <button type="button" className={`${btnSecondary} border-line`} aria-pressed={showHistory} onClick={onToggleHistory}>
            <History className="size-4" aria-hidden /> {showHistory ? 'Hide' : 'Show'} last 24 hours
          </button>
        )}
        {canRecord && (
          <button type="button" className={`${btnSecondary} border-line`} onClick={onRecord}>
            <MapPin className="size-4" aria-hidden /> Record position
          </button>
        )}
        <Link to={`/fleet/${v.id}`} className="mt-1 text-sm font-semibold text-primary hover:underline">
          Open vehicle profile →
        </Link>
      </div>
    </Card>
  )
}
