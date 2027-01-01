import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { inputClass } from '../../components/ui/buttons'
import { Field, FormActions, FormError } from '../../components/ui/Form'
import { Modal } from '../../components/ui/Modal'
import { LoadingState } from '../../components/ui/States'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { toZonedInput, zonedInputToIso, isValidZonedInput } from '../../lib/time'
import type { Bay, Route } from '../../lib/types'
import type { Candidate, Order } from './types'

const message = (err: unknown) => (err instanceof ApiError ? err.message : 'Something went wrong.')

function useAction() {
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async (e: FormEvent, action: () => Promise<void>) => {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await action()
    } catch (err) {
      setError(message(err))
      setBusy(false)
    }
  }
  return { error, setError, busy, run }
}

export function OrderModal({ order, onClose, onSaved }: { order?: Order; onClose: () => void; onSaved: (o: Order) => void }) {
  const routes = useApi<Route[]>('/routes')
  const form = useAction()
  const [values, setValues] = useState({
    customer: order?.customer ?? '',
    route_id: order ? String(order.route.id) : '',
    weight: order ? String(order.weight_tonnes) : '',
    priority: order?.priority ?? 'normal',
    required_by: order?.required_by ? toZonedInput(new Date(order.required_by)) : '',
    notes: order?.notes ?? '',
  })
  const set = (key: keyof typeof values) => (e: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [key]: e.target.value }))

  const submit = (e: FormEvent) =>
    form.run(e, async () => {
      onSaved(
        await api<Order>(order ? `/orders/${order.id}` : '/orders', {
          method: order ? 'PATCH' : 'POST',
          body: JSON.stringify({
            customer: values.customer,
            route_id: Number(values.route_id),
            weight_tonnes: Number(values.weight),
            priority: values.priority,
            required_by: isValidZonedInput(values.required_by) ? zonedInputToIso(values.required_by) : null,
            notes: values.notes.trim() || null,
          }),
        }),
      )
    })

  return (
    <Modal title={order ? `Edit ${order.number}` : 'New delivery order'} onClose={onClose}>
      {!routes.data ? (
        routes.error ? <FormError message={routes.error.message} /> : <LoadingState />
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <FormError message={form.error} />
          <Field id="order-customer" label="Customer">
            <input id="order-customer" required minLength={2} maxLength={120} value={values.customer} onChange={set('customer')} className={inputClass} />
          </Field>
          <Field id="order-route" label="Route" hint={routes.data.length === 0 ? 'Add a route on the Dispatch page first.' : undefined}>
            <select id="order-route" required value={values.route_id} onChange={set('route_id')} className={inputClass}>
              <option value="">Select route…</option>
              {routes.data.filter((r) => r.is_active).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="order-weight" label="Load weight (tonnes)">
              <input id="order-weight" type="number" required min="0.01" max="100" step="0.01" value={values.weight} onChange={set('weight')} className={inputClass} />
            </Field>
            <Field id="order-priority" label="Priority">
              <select id="order-priority" value={values.priority} onChange={set('priority')} className={inputClass}>
                <option value="low">Low</option>
                <option value="normal">Normal</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </select>
            </Field>
          </div>
          <Field id="order-required" label="Deliver by (EAT, optional)">
            <input id="order-required" type="datetime-local" value={values.required_by} onChange={set('required_by')} className={inputClass} />
          </Field>
          <Field id="order-notes" label="Notes (optional)">
            <textarea id="order-notes" rows={2} maxLength={500} value={values.notes} onChange={set('notes')} className={`${inputClass} h-auto py-2`} />
          </Field>
          <FormActions submitLabel={order ? 'Save order' : 'Create order'} submitting={form.busy} onCancel={onClose} />
        </form>
      )}
    </Modal>
  )
}

export function AssignModal({ order, onClose, onSaved }: { order: Order; onClose: () => void; onSaved: (o: Order) => void }) {
  const [start, setStart] = useState(() => toZonedInput(new Date(Date.now() + 15 * 60_000)))
  const [end, setEnd] = useState(() => toZonedInput(new Date(Date.now() + 135 * 60_000)))
  const [bay, setBay] = useState('')
  const [truck, setTruck] = useState('')
  const form = useAction()
  const bays = useApi<Bay[]>('/bays')
  const valid = isValidZonedInput(start) && isValidZonedInput(end) && end > start
  const window = valid
    ? new URLSearchParams({ start: zonedInputToIso(start), end: zonedInputToIso(end) }).toString()
    : null
  const candidates = useApi<Candidate[]>(window && `/orders/${order.id}/candidates?${window}`)
  const eligible = candidates.data?.filter((c) => c.eligible) ?? []
  // Follow the suggestion until the user picks another eligible truck.
  const chosen = eligible.find((c) => String(c.truck.id) === truck) ?? eligible.find((c) => c.suggested)
  const blocked = candidates.data?.filter((c) => !c.eligible) ?? []

  const submit = (e: FormEvent) =>
    form.run(e, async () => {
      if (!valid || !chosen) {
        throw new ApiError(0, valid ? 'No eligible truck for that time.' : 'The end must be after the start.')
      }
      onSaved(
        await api<Order>(`/orders/${order.id}/assign`, {
          method: 'POST',
          body: JSON.stringify({ truck_id: chosen.truck.id, bay_id: Number(bay), start: zonedInputToIso(start), end: zonedInputToIso(end) }),
        }),
      )
    })

  return (
    <Modal title={`Assign a truck · ${order.number}`} description={`${order.weight_tonnes} t, ${order.route.label}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <FormError message={form.error ?? candidates.error?.message ?? null} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="assign-start" label="Loading from (EAT)">
            <input id="assign-start" type="datetime-local" required value={start} onChange={(e) => setStart(e.target.value)} className={inputClass} />
          </Field>
          <Field id="assign-end" label="Loading until (EAT)">
            <input id="assign-end" type="datetime-local" required value={end} onChange={(e) => setEnd(e.target.value)} className={inputClass} />
          </Field>
        </div>
        <Field id="assign-bay" label="Loading bay">
          <select id="assign-bay" required value={bay} onChange={(e) => setBay(e.target.value)} className={inputClass}>
            <option value="">Select bay…</option>
            {bays.data?.filter((b) => b.is_active).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </Field>
        <Field id="assign-truck" label="Truck and driver"
          hint={chosen?.suggested ? 'Suggested: the smallest eligible truck that fits the load.' : undefined}>
          <select id="assign-truck" required value={chosen ? String(chosen.truck.id) : ''} onChange={(e) => setTruck(e.target.value)} className={inputClass}>
            {eligible.length === 0 && <option value="">{candidates.loading ? 'Checking trucks…' : 'No eligible truck'}</option>}
            {eligible.map((c) => (
              <option key={c.truck.id} value={c.truck.id}>
                {c.truck.label} · {c.capacity_tonnes} t · {c.driver_name}
              </option>
            ))}
          </select>
        </Field>
        {blocked.length > 0 && (
          <details className="text-sm text-ink-muted">
            <summary className="cursor-pointer font-semibold text-ink">{blocked.length} truck(s) not available</summary>
            <ul className="mt-1 max-h-40 space-y-1 overflow-y-auto">
              {blocked.map((c) => <li key={c.truck.id}><span className="font-semibold text-ink">{c.truck.label}:</span> {c.reasons.join(' ')}</li>)}
            </ul>
            <p className="mt-1">Drivers are assigned on the <Link to="/fleet" className="font-semibold text-primary underline">Fleet page</Link>.</p>
          </details>
        )}
        <FormActions submitLabel="Assign and book bay" submitting={form.busy} onCancel={onClose} />
      </form>
    </Modal>
  )
}

export function CancelOrderModal({ order, onClose, onSaved }: { order: Order; onClose: () => void; onSaved: (o: Order) => void }) {
  const [reason, setReason] = useState('')
  const form = useAction()
  const submit = (e: FormEvent) =>
    form.run(e, async () => {
      onSaved(await api<Order>(`/orders/${order.id}/cancel`, { method: 'POST', body: JSON.stringify({ reason }) }))
    })
  return (
    <Modal title={`Cancel ${order.number}`} description="Any bay booking for it is released." onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <FormError message={form.error} />
        <Field id="cancel-reason" label="Reason">
          <input id="cancel-reason" required minLength={3} maxLength={255} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
        </Field>
        <FormActions submitLabel="Cancel order" submitting={form.busy} onCancel={onClose} />
      </form>
    </Modal>
  )
}
