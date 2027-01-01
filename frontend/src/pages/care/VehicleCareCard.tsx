import { Link } from 'react-router'
import { Card, CardHeader } from '../../components/ui/Card'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { useApi } from '../../hooks/useApi'
import { formatDate, formatDuration } from '../../lib/format'
import { money, SERVICE_STATE, type CareOverview, type FuelOverview } from './types'

/** Maintenance and fuel summary on the vehicle profile. */
export function VehicleCareCard({ truckId }: { truckId: number }) {
  const care = useApi<CareOverview>(`/vehicle-care/overview?days=365&truck_id=${truckId}`)
  const fuel = useApi<FuelOverview>(`/fuel?days=90&truck_id=${truckId}`)
  const stats = care.data?.vehicles[0]

  return (
    <Card className="xl:col-span-2">
      <CardHeader title="Maintenance and fuel" subtitle="Maintenance over 12 months, fuel over 90 days"
        action={
          <span className="flex gap-3 text-sm font-semibold">
            <Link to={`/vehicle-maintenance?truck=${truckId}`} className="text-primary hover:underline">Maintenance →</Link>
            <Link to={`/fuel?truck=${truckId}`} className="text-primary hover:underline">Fuel →</Link>
          </span>
        } />
      {care.error && !care.data ? <ErrorState message={care.error.message} onRetry={care.refetch} /> : !care.data ? <LoadingState /> : (
        <div className="grid gap-4 text-sm md:grid-cols-3">
          <div>
            <h3 className="font-semibold text-ink">Service due</h3>
            {care.data.services.length === 0 && <p className="text-ink-muted">No service plan</p>}
            {care.data.services.map((s) => <p key={s.plan_id} className="text-ink">{s.title}: {SERVICE_STATE[s.state].label}, {s.summary}</p>)}
          </div>
          <div>
            <h3 className="font-semibold text-ink">History</h3>
            {care.data.records.slice(0, 3).map((r) => <p key={r.id} className="text-ink">{formatDate(r.performed_on)}: {r.description}</p>)}
            {care.data.faults.slice(0, 3).map((f) => <p key={f.id} className="text-ink">{f.number}: {f.description}{!f.restored_at && ' (open)'}</p>)}
            {care.data.records.length + care.data.faults.length === 0 && <p className="text-ink-muted">Nothing recorded</p>}
          </div>
          <div>
            <h3 className="font-semibold text-ink">Totals</h3>
            <p className="text-ink">Maintenance: {money((stats?.service_cost ?? 0) + (stats?.parts_cost ?? 0))}</p>
            <p className="text-ink">Downtime: {stats?.downtime_minutes ? formatDuration(stats.downtime_minutes) : 'none'}</p>
            <p className="text-ink">Fuel: {fuel.data ? money(fuel.data.cost) : '…'}</p>
            <p className="text-ink">Consumption: {fuel.data?.km_per_litre ? `${fuel.data.km_per_litre} km/l` : 'not yet measurable'}</p>
          </div>
        </div>
      )}
    </Card>
  )
}
