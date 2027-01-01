import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { useAuth } from '../../auth/context'
import { Card, CardHeader } from '../../components/ui/Card'
import { VehicleCareCard } from '../care/VehicleCareCard'
import { PageHeader } from '../../components/ui/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { formatDate, formatDateTime, formatNumber, humanize } from '../../lib/format'
import type { TruckDetail } from '../../lib/types'
import { SOURCE_LABEL, type Position } from '../command/types'
import { DriverHistory } from './DriverHistory'

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-ink-muted">{label}</dt>
      <dd className="font-semibold text-ink">{children ?? <span className="font-normal text-ink-muted">Not recorded</span>}</dd>
    </div>
  )
}

export function VehicleProfilePage() {
  const id = Number(useParams().truckId)
  const canViewHistory = useAuth().hasRole('operations', 'fleet_manager', 'compliance')
  const truck = useApi<TruckDetail>(`/trucks/${id}`)
  const positions = useApi<Position[]>(canViewHistory ? `/trucks/${id}/positions?hours=168` : null)
  const t = truck.data

  if (truck.error && !t) return <ErrorState message={truck.error.message} onRetry={truck.refetch} />
  if (!t) return <LoadingState />

  const recent = [...(positions.data ?? [])].reverse().slice(0, 20)
  return (
    <>
      <Link to={`/fleet?truck=${t.id}`} className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline">
        <ArrowLeft className="size-4" aria-hidden /> Fleet register
      </Link>
      <PageHeader title={t.registration} description={[t.make, t.model].filter(Boolean).join(' ') || 'Make not recorded'}
        actions={<StatusBadge status={t.status} />} />

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Vehicle" />
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <Fact label="Category">{t.category && humanize(t.category)}</Fact>
            <Fact label="Manufacturing year">{t.year}</Fact>
            <Fact label="Fuel type">{t.fuel_type && (t.fuel_type === 'cng' ? 'CNG' : humanize(t.fuel_type))}</Fact>
            <Fact label="Load capacity">{t.capacity_tonnes} t</Fact>
            <Fact label="Odometer">{t.odometer_km != null && `${formatNumber(t.odometer_km)} km`}</Fact>
            <Fact label="Condition">{t.condition && humanize(t.condition)}</Fact>
            <Fact label="Assigned driver">{t.driver?.label ?? 'Unassigned'}</Fact>
            <Fact label="Loads, last 30 days">{t.loads_completed_30d}</Fact>
            <Fact label="Last route">{t.last_route}</Fact>
          </dl>
        </Card>

        <Card>
          <CardHeader title="Documents" subtitle="Insurance, inspection and licences"
            action={<Link to={`/compliance?truck=${t.id}`} className="text-sm font-semibold text-primary hover:underline">Manage →</Link>} />
          {t.documents.length === 0 ? (
            <EmptyState title="No documents recorded" />
          ) : (
            <ul className="divide-y divide-line text-sm">
              {t.documents.map((d) => (
                <li key={d.doc_type} className="flex flex-wrap justify-between gap-2 py-2">
                  <span className="font-semibold text-ink">{humanize(d.doc_type)}</span>
                  <span className={d.days_remaining < 0 ? 'font-semibold text-red-600' : 'text-ink'}>
                    {d.days_remaining < 0 ? 'Expired' : 'Expires'} {formatDate(d.expires_on)}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {!t.compliance.eligible && (
            <p role="note" className="mt-2 text-sm font-semibold text-red-700">{t.compliance.issues.join(' ')}</p>
          )}
        </Card>

        {canViewHistory && (
          <>
            <VehicleCareCard truckId={t.id} />
            <Card>
              <CardHeader title="Driver assignments" />
              <DriverHistory truckId={t.id} version={0} />
            </Card>
            <Card>
              <CardHeader title="Location history" subtitle="Newest 20 positions from the last 7 days" />
              {positions.error && !positions.data ? (
                <ErrorState message={positions.error.message} onRetry={positions.refetch} />
              ) : !positions.data ? (
                <LoadingState />
              ) : recent.length === 0 ? (
                <EmptyState title="No positions recorded" />
              ) : (
                <ul className="max-h-80 divide-y divide-line overflow-y-auto text-sm">
                  {recent.map((p) => (
                    <li key={`${p.recorded_at}-${p.source}`} className="flex flex-wrap justify-between gap-2 py-2">
                      <span className="font-semibold text-ink">{formatDateTime(p.recorded_at)}</span>
                      <span className="text-ink">{p.latitude.toFixed(4)}, {p.longitude.toFixed(4)}</span>
                      <span className="text-ink-muted">{SOURCE_LABEL[p.source]}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        )}
      </div>
    </>
  )
}
