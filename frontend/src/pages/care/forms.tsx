import { useState, type FormEvent } from 'react'
import { inputClass } from '../../components/ui/buttons'
import { Field, FormActions, FormError } from '../../components/ui/Form'
import { Modal } from '../../components/ui/Modal'
import { api, ApiError } from '../../lib/api'
import { isValidZonedInput, toZonedInput, zonedInputToIso } from '../../lib/time'
import type { Truck } from '../../lib/types'

export type FieldSpec = {
  name: string
  label: string
  type?: 'text' | 'number' | 'date' | 'datetime-local' | 'select' | 'checkbox'
  options?: [string, string][]
  required?: boolean
  min?: number
  step?: number
  initial?: string
}

interface Props {
  title: string
  description?: string
  fields: FieldSpec[]
  trucks: Truck[]
  truckId?: number
  submitLabel: string
  path: string
  /** Extra values sent with the form. */
  extra?: Record<string, unknown>
  onClose: () => void
  onSaved: () => void
}

const today = () => toZonedInput(new Date()).slice(0, 10)

/** Posts one truck-related record. The server validates; its message is shown on failure. */
export function CareForm({ title, description, fields, trucks, truckId, submitLabel, path, extra, onClose, onSaved }: Props) {
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries([
      ['truck_id', truckId ? String(truckId) : ''],
      ...fields.map((f) => [
        f.name,
        f.initial ?? (f.type === 'date' ? today() : f.type === 'datetime-local' ? toZonedInput(new Date()) : f.type === 'checkbox' ? 'yes' : (f.options?.[0]?.[0] ?? '')),
      ]),
    ]),
  )
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (name: string, value: string) => setValues((v) => ({ ...v, [name]: value }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const body: Record<string, unknown> = { truck_id: Number(values.truck_id), ...extra }
    for (const f of fields) {
      const v = values[f.name].trim()
      if (f.type === 'checkbox') body[f.name] = v === 'yes'
      else if (f.type === 'datetime-local') {
        if (!isValidZonedInput(v)) return setError(`Enter ${f.label.toLowerCase()}.`)
        body[f.name] = zonedInputToIso(v)
      } else body[f.name] = v === '' ? null : f.type === 'number' ? Number(v) : v
    }
    setBusy(true)
    setError(null)
    try {
      await api(path, { method: 'POST', body: JSON.stringify(body) })
      onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong.')
      setBusy(false)
    }
  }

  return (
    <Modal title={title} description={description} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <FormError message={error} />
        <Field id="care-truck" label="Truck">
          <select id="care-truck" required value={values.truck_id} onChange={(e) => set('truck_id', e.target.value)} className={inputClass}>
            <option value="">Select truck…</option>
            {trucks.map((t) => <option key={t.id} value={t.id}>{t.registration}</option>)}
          </select>
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          {fields.map((f) =>
            f.type === 'checkbox' ? (
              <label key={f.name} className="flex items-center gap-2 text-sm font-semibold text-ink sm:col-span-2">
                <input type="checkbox" checked={values[f.name] === 'yes'} onChange={(e) => set(f.name, e.target.checked ? 'yes' : '')} />
                {f.label}
              </label>
            ) : (
              <Field key={f.name} id={`care-${f.name}`} label={f.label}>
                {f.type === 'select' ? (
                  <select id={`care-${f.name}`} value={values[f.name]} onChange={(e) => set(f.name, e.target.value)} className={inputClass}>
                    {f.options!.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                  </select>
                ) : (
                  <input id={`care-${f.name}`} type={f.type ?? 'text'} required={f.required} min={f.min} step={f.step}
                    value={values[f.name]} onChange={(e) => set(f.name, e.target.value)} className={inputClass} />
                )}
              </Field>
            ),
          )}
        </div>
        <FormActions submitLabel={submitLabel} submitting={busy} onCancel={onClose} />
      </form>
    </Modal>
  )
}
