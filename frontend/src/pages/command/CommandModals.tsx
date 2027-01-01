import { useState, type FormEvent } from 'react'
import { btnPrimary, btnSmallGhost, inputClass } from '../../components/ui/buttons'
import { Field, FormActions, FormError } from '../../components/ui/Form'
import { Modal } from '../../components/ui/Modal'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import type { Device, MapVehicle, Site } from './types'

const message = (err: unknown) => (err instanceof ApiError ? err.message : 'Something went wrong.')

function useSubmit(action: (data: FormData) => Promise<void>) {
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    setError(null)
    setSubmitting(true)
    try {
      await action(data)
    } catch (err) {
      setError(message(err))
    } finally {
      setSubmitting(false)
    }
  }
  return { error, submitting, submit }
}

function Coordinates({ site }: { site?: Site }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field id="latitude" label="Latitude" hint="South is negative, e.g. -1.2921">
        <input id="latitude" name="latitude" type="number" step="any" min={-90} max={90} required
          defaultValue={site?.latitude} className={inputClass} />
      </Field>
      <Field id="longitude" label="Longitude" hint="e.g. 36.8219">
        <input id="longitude" name="longitude" type="number" step="any" min={-180} max={180} required
          defaultValue={site?.longitude} className={inputClass} />
      </Field>
    </div>
  )
}

export function PositionModal({ vehicle, onClose, onSaved }: { vehicle: MapVehicle; onClose: () => void; onSaved: () => void }) {
  const form = useSubmit(async (data) => {
    await api(`/trucks/${vehicle.id}/positions`, {
      method: 'POST',
      body: JSON.stringify({
        latitude: Number(data.get('latitude')),
        longitude: Number(data.get('longitude')),
        note: String(data.get('note')).trim() || null,
      }),
    })
    onSaved()
  })
  return (
    <Modal title={`Record position · ${vehicle.registration}`} description="For a location reported by phone or radio. It is stored as entered manually, at the current time." onClose={onClose}>
      <form onSubmit={form.submit} className="space-y-4">
        <FormError message={form.error} />
        <Coordinates />
        <Field id="note" label="Note (optional)">
          <input id="note" name="note" maxLength={255} className={inputClass} />
        </Field>
        <FormActions submitLabel="Save position" submitting={form.submitting} onCancel={onClose} />
      </form>
    </Modal>
  )
}

export function SitesModal({ sites, missing, onClose, onSaved }: {
  sites: Site[]
  missing: string[]
  onClose: () => void
  onSaved: (name: string) => void
}) {
  const [name, setName] = useState(missing[0] ?? sites[0]?.name ?? '')
  const form = useSubmit(async (data) => {
    await api('/sites', {
      method: 'PUT',
      body: JSON.stringify({ name, latitude: Number(data.get('latitude')), longitude: Number(data.get('longitude')) }),
    })
    onSaved(name)
  })
  const site = sites.find((s) => s.name === name)
  return (
    <Modal title="Site coordinates" description="Places your routes start and end. Use the same name as the route." onClose={onClose}>
      <form onSubmit={form.submit} className="space-y-4">
        <FormError message={form.error} />
        <Field id="site-name" label="Site name" hint={missing.length ? `Without coordinates: ${missing.join(', ')}` : undefined}>
          <input id="site-name" list="site-names" required minLength={2} maxLength={80} value={name}
            onChange={(e) => setName(e.target.value)} className={inputClass} />
          <datalist id="site-names">
            {[...missing, ...sites.map((s) => s.name)].map((n) => <option key={n} value={n} />)}
          </datalist>
        </Field>
        <Coordinates key={site?.id ?? 'new'} site={site} />
        <FormActions submitLabel="Save site" submitting={form.submitting} onCancel={onClose} />
      </form>
    </Modal>
  )
}

export function DevicesModal({ vehicles, onClose }: { vehicles: MapVehicle[]; onClose: () => void }) {
  const toast = useToast()
  const [version, setVersion] = useState(0)
  const [toggleError, setToggleError] = useState<string | null>(null)
  const [issued, setIssued] = useState<{ name: string; key: string } | null>(null)
  const devices = useApi<Device[]>(`/tracking-devices?v=${version}`)
  const form = useSubmit(async (data) => {
    const created = await api<Device & { key: string }>('/tracking-devices', {
      method: 'POST',
      body: JSON.stringify({ truck_id: Number(data.get('truck_id')), name: String(data.get('name')).trim() }),
    })
    setIssued(created)
    setVersion((v) => v + 1)
  })
  const toggle = async (d: Device) => {
    setToggleError(null)
    try {
      await api(`/tracking-devices/${d.id}`, { method: 'PATCH', body: JSON.stringify({ is_active: !d.is_active }) })
      toast.success(`${d.name} ${d.is_active ? 'disabled' : 'enabled'}`)
      setVersion((v) => v + 1)
    } catch (err) {
      setToggleError(message(err))
    }
  }
  return (
    <Modal title="Tracking devices" wide onClose={onClose}
      description="GPS units or telematics feeds allowed to report a truck's position to POST /api/telematics/positions.">
      {issued && (
        <div role="status" className="mb-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <p className="font-semibold">Key for {issued.name}. Copy it now: it is not shown again.</p>
          <code className="mt-1 block break-all">{issued.key}</code>
        </div>
      )}
      <FormError message={toggleError} />
      {devices.error && !devices.data ? (
        <ErrorState message={devices.error.message} onRetry={devices.refetch} />
      ) : !devices.data ? (
        <LoadingState />
      ) : devices.data.length === 0 ? (
        <EmptyState title="No tracking devices yet" />
      ) : (
        <ul className="mb-4 divide-y divide-line text-sm">
          {devices.data.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-2 py-2">
              <span className="font-semibold text-ink">{d.name}</span>
              <span className="text-ink-muted">
                {d.registration} · last report {d.last_seen_at ? formatDateTime(d.last_seen_at) : 'never'}
              </span>
              <button type="button" className={`${btnSmallGhost} ml-auto`} onClick={() => toggle(d)}>
                {d.is_active ? 'Disable' : 'Enable'}
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={form.submit} className="space-y-3 border-t border-line pt-4">
        <FormError message={form.error} />
        <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <Field id="device-name" label="Device name">
            <input id="device-name" name="name" required minLength={2} maxLength={80} className={inputClass} />
          </Field>
          <Field id="device-truck" label="Truck">
            <select id="device-truck" name="truck_id" required className={inputClass}>
              {vehicles.map((v) => <option key={v.id} value={v.id}>{v.registration}</option>)}
            </select>
          </Field>
          <button type="submit" className={btnPrimary} disabled={form.submitting}>Register</button>
        </div>
      </form>
    </Modal>
  )
}
