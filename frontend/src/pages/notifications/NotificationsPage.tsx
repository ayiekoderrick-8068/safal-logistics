import { useState } from 'react'
import { btnPrimary, btnSecondary, btnSmallGhost, inputClass } from '../../components/ui/buttons'
import { Card, CardHeader } from '../../components/ui/Card'
import { PageHeader } from '../../components/ui/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'

interface NotificationSettings {
  push_configured: boolean
  email_configured: boolean
  public_key: string | null
  email: string
  preference: { min_severity: 'warning' | 'critical'; email_enabled: boolean }
  devices: { id: number; device: string; endpoint: string }[]
}

const supported = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

function keyBytes(base64: string) {
  const raw = atob((base64 + '='.repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(raw, (c) => c.charCodeAt(0))
}

function deviceName() {
  const ua = navigator.userAgent
  const system = /iPhone|iPad/.test(ua) ? 'iPhone or iPad' : /Android/.test(ua) ? 'Android' : /Mac/.test(ua) ? 'Mac' : /Windows/.test(ua) ? 'Windows' : 'Computer'
  const browser = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : 'Browser'
  return `${browser} on ${system}`
}

export function NotificationsPage() {
  const toast = useToast()
  const settings = useApi<NotificationSettings>('/notifications/settings')
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const s = settings.data

  if (!s) return settings.error ? <ErrorState message={settings.error.message} onRetry={settings.refetch} /> : <LoadingState />

  const run = async (action: () => Promise<string>) => {
    setBusy(true)
    setProblem(null)
    try {
      toast.success(await action())
      settings.refetch()
    } catch (err) {
      setProblem(err instanceof ApiError || err instanceof Error ? err.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }
  const enable = () =>
    run(async () => {
      if ((await Notification.requestPermission()) !== 'granted') {
        throw new Error('Notifications are blocked for this site. Allow them in the browser settings, then try again.')
      }
      await navigator.serviceWorker.register('/sw.js')
      const registration = await navigator.serviceWorker.ready
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyBytes(s.public_key!),
      })
      await api('/notifications/devices', {
        method: 'POST',
        body: JSON.stringify({ ...subscription.toJSON(), device: deviceName() }),
      })
      return 'Notifications enabled on this device'
    })
  const save = (preference: NotificationSettings['preference']) =>
    run(async () => {
      await api('/notifications/preference', { method: 'PUT', body: JSON.stringify(preference) })
      return 'Preference saved'
    })
  const test = () =>
    run(async () => {
      const r = await api<{ pushes_sent: number; emails_sent: number }>('/notifications/test', { method: 'POST' })
      if (!r.pushes_sent && !r.emails_sent) throw new Error('Nothing could be sent. Enable a device or email first.')
      return `Test sent: ${r.pushes_sent} push, ${r.emails_sent} email`
    })

  return (
    <>
      <PageHeader title="Notifications" description="Get fleet alerts on your phone or by email." />
      {problem && <p role="alert" className="mb-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{problem}</p>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Phone and browser" subtitle="Open LogiTrack on the phone you want, then enable it here" />
          {!s.push_configured ? (
            <p className="text-sm text-ink">Not set up on this server yet. An administrator needs to add push keys (see docs/FLEET.md).</p>
          ) : !supported() ? (
            <p className="text-sm text-ink">This browser cannot receive notifications. On iPhone, add LogiTrack to the Home Screen and open it from there. The site must use HTTPS.</p>
          ) : (
            <button type="button" className={btnPrimary} disabled={busy} onClick={enable}>Enable on this device</button>
          )}
          {s.devices.length === 0 ? <EmptyState title="No devices enabled" /> : (
            <ul className="mt-3 divide-y divide-line text-sm">
              {s.devices.map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-2 py-2">
                  <span className="font-semibold text-ink">{d.device}</span>
                  <button type="button" className={btnSmallGhost}
                    onClick={() => run(async () => { await api(`/notifications/devices/${d.id}`, { method: 'DELETE' }); return 'Device removed' })}>
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card>
          <CardHeader title="What to send" />
          <label className="block text-sm text-ink-muted">Which alerts to send
            <select value={s.preference.min_severity} className={inputClass} disabled={busy}
              onChange={(e) => save({ ...s.preference, min_severity: e.target.value as 'warning' | 'critical' })}>
              <option value="critical">Critical only</option>
              <option value="warning">Critical and warnings</option>
            </select>
          </label>
          <label className="mt-3 flex items-center gap-2 text-sm font-semibold text-ink">
            <input type="checkbox" checked={s.preference.email_enabled} disabled={busy || !s.email_configured}
              onChange={(e) => save({ ...s.preference, email_enabled: e.target.checked })} />
            Also email {s.email}
          </label>
          {!s.email_configured && <p className="text-sm text-ink-muted">Email is not set up on this server.</p>}
          <button type="button" className={`${btnSecondary} mt-4`} disabled={busy} onClick={test}>Send a test</button>
          <p className="mt-3 text-sm text-ink-muted">New alerts are sent by the background worker, so it must be running.</p>
        </Card>
      </div>
    </>
  )
}
