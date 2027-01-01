import clsx from 'clsx'
import { CircleCheck, MapPin, Pause, Radio, Search, Send, Truck, Wrench } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useAuth } from '../../auth/context'
import { btnSecondary, inputClass } from '../../components/ui/buttons'
import { Card } from '../../components/ui/Card'
import { FilterSelect } from '../../components/ui/FilterSelect'
import { PageHeader } from '../../components/ui/PageHeader'
import { SampleDataBanner } from '../../components/ui/SampleDataBanner'
import { StatCard } from '../../components/ui/StatCard'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { formatDateTime, formatNumber } from '../../lib/format'
import { basemapKind } from './basemap'
import { DevicesModal, PositionModal, SitesModal } from './CommandModals'
import { FleetMap } from './FleetMap'
import { MAP_STATUSES, statusInfo, type CommandCentre, type Position } from './types'
import { VehiclePanel } from './VehiclePanel'

const REFRESH_MS = 30_000

export function CommandCentrePage() {
  const { hasRole } = useAuth()
  const toast = useToast()
  const [selectedId, setSelected] = useState<number | null>(null)
  const [status, setStatus] = useState('')
  const [query, setQuery] = useState('')
  const [showHistory, setShowHistory] = useState(false)
  const [dialog, setDialog] = useState<'position' | 'sites' | 'devices' | null>(null)
  const { data, error, refetch } = useApi<CommandCentre>('/command-centre')
  const history = useApi<Position[]>(showHistory && selectedId ? `/trucks/${selectedId}/positions?hours=24` : null)

  useEffect(() => {
    const timer = setInterval(refetch, REFRESH_MS)
    return () => clearInterval(timer)
  }, [refetch])

  const select = useCallback((id: number) => setSelected(id), [])

  if (!data) {
    return error ? <ErrorState message={error.message} onRetry={refetch} /> : <LoadingState label="Loading fleet…" />
  }

  const q = query.trim().toLowerCase()
  const vehicles = data.vehicles.filter(
    (v) => (!status || v.map_status === status) && `${v.registration} ${v.driver_name ?? ''}`.toLowerCase().includes(q),
  )
  const selected = data.vehicles.find((v) => v.id === selectedId)
  const count = (s: keyof CommandCentre['counts']) => data.counts[s] ?? 0
  const simulated = data.vehicles.some((v) => v.position?.source === 'simulated')
  const trail = showHistory && !history.loading ? (history.data ?? []) : []
  const historyNote = history.error
    ? history.error.message
    : history.loading
      ? 'Loading history…'
      : trail.length < 2
        ? 'Not enough recorded positions in the last 24 hours to draw a path.'
        : `${trail.length} positions, from ${formatDateTime(trail[0].recorded_at)}.`

  return (
    <>
      <PageHeader
        title="Fleet Command Centre"
        description={`Updated ${formatDateTime(data.generated_at)} · refreshes every 30 seconds`}
        actions={
          <>
            {hasRole('operations', 'fleet_manager') && (
              <button type="button" className={btnSecondary} onClick={() => setDialog('sites')}>
                <MapPin className="size-4" aria-hidden /> Sites
              </button>
            )}
            {hasRole('fleet_manager') && (
              <button type="button" className={btnSecondary} onClick={() => setDialog('devices')}>
                <Radio className="size-4" aria-hidden /> Tracking devices
              </button>
            )}
          </>
        }
      />
      {data.sample_data && <SampleDataBanner />}
      {error && <p role="alert" className="mb-3 text-sm font-semibold text-red-700">Live update failed: {error.message}</p>}
      {simulated && (
        <p role="note" className="mb-4 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-900">
          <strong>Simulated positions.</strong> Markers with a dashed outline are demonstration data on straight lines
          between sites, not GPS readings or road routes.
        </p>
      )}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-5">
        <StatCard compact icon={Truck} tone="blue" label="Fleet" value={formatNumber(data.vehicles.length)} />
        <StatCard compact icon={CircleCheck} tone="green" label="Available" value={formatNumber(count('available'))}
          note={`${count('loading')} loading`} />
        <StatCard compact icon={Send} tone="teal" label="In transit" value={formatNumber(count('in_transit'))} />
        <StatCard compact icon={Pause} tone="amber" label="Idle" value={formatNumber(count('idle'))} note="Stopped on a trip" />
        <StatCard compact icon={Wrench} tone="red" label="Maintenance" value={formatNumber(count('maintenance'))}
          note={`${count('out_of_service')} out of service`} />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[280px_1fr_320px]">
        <Card className="order-2 flex max-h-[640px] flex-col xl:order-1">
          <label className="relative mb-2">
            <span className="sr-only">Search vehicles</span>
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted" aria-hidden />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Registration or driver"
              className={`${inputClass} pl-9`} />
          </label>
          <FilterSelect label="Filter by status" value={status} onChange={setStatus}
            options={[{ value: '', label: 'Status: All' }, ...MAP_STATUSES]} />
          {vehicles.length === 0 ? (
            <EmptyState title={data.vehicles.length ? 'No vehicles match' : 'No vehicles registered yet'} />
          ) : (
            <ul className="mt-2 min-h-0 flex-1 divide-y divide-line overflow-y-auto">
              {vehicles.map((v) => (
                <li key={v.id}>
                  <button type="button" onClick={() => setSelected(v.id)} aria-pressed={v.id === selectedId}
                    className={clsx('flex w-full items-center gap-3 rounded-lg px-2 py-2.5 text-left hover:bg-surface-muted',
                      v.id === selectedId && 'bg-sky-50')}>
                    <span className="size-2.5 shrink-0 rounded-full" style={{ background: statusInfo(v.map_status).color }} aria-hidden />
                    <span className="min-w-0">
                      <span className="block font-semibold text-ink">{v.registration}</span>
                      <span className="block truncate text-xs text-ink-muted">
                        {statusInfo(v.map_status).label} · {v.position ? (v.driver_name ?? 'No driver') : 'No position'}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <section className="card order-1 h-[420px] overflow-hidden xl:order-2 xl:h-[640px]">
          <FleetMap vehicles={vehicles} sites={data.sites} selectedId={selectedId} trail={trail} onSelect={select} />
        </section>

        <div className="order-3">
          {selected ? (
            <VehiclePanel vehicle={selected} canViewHistory={hasRole('operations', 'fleet_manager', 'compliance')}
              canRecord={hasRole('operations', 'fleet_manager')} showHistory={showHistory} historyNote={historyNote}
              onToggleHistory={() => setShowHistory((v) => !v)} onRecord={() => setDialog('position')} />
          ) : (
            <Card><EmptyState title="Select a vehicle">Choose a marker or a row to see its details.</EmptyState></Card>
          )}
        </div>
      </div>

      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink" aria-label="Map legend">
        {MAP_STATUSES.map((s) => (
          <li key={s.value} className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-full" style={{ background: s.color }} aria-hidden /> {s.label}
          </li>
        ))}
        {basemapKind === 'outline' && <li className="text-ink-muted">Outline map: street tiles are turned off.</li>}
      </ul>

      {dialog === 'position' && selected && (
        <PositionModal vehicle={selected} onClose={() => setDialog(null)}
          onSaved={() => { setDialog(null); refetch(); history.refetch(); toast.success('Position recorded') }} />
      )}
      {dialog === 'sites' && (
        <SitesModal sites={data.sites} missing={data.sites_without_coordinates} onClose={() => setDialog(null)}
          onSaved={(name) => { setDialog(null); refetch(); toast.success(`${name} saved`) }} />
      )}
      {dialog === 'devices' && <DevicesModal vehicles={data.vehicles} onClose={() => setDialog(null)} />}
    </>
  )
}
