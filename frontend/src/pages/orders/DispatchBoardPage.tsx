import clsx from 'clsx'
import { Plus, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../../auth/context'
import { btnPrimary, btnSmallGhost, btnSmallPrimary, inputClass } from '../../components/ui/buttons'
import { PageHeader } from '../../components/ui/PageHeader'
import { SampleDataBanner } from '../../components/ui/SampleDataBanner'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useToast } from '../../components/ui/toastContext'
import { useApi } from '../../hooks/useApi'
import { api, ApiError } from '../../lib/api'
import { formatDateTime, humanize } from '../../lib/format'
import type { Dispatch, Meta, Schedule } from '../../lib/types'
import { DeliverModal, NewDispatchModal } from '../dispatch/DispatchModals'
import { EventModal } from '../loading/EventModal'
import { EVENT_LABELS, nextEvent, type ScheduleEvent } from '../loading/events'
import { AssignModal, CancelOrderModal, OrderModal } from './OrderModals'
import { STAGES, type Board, type Order } from './types'

type Dialog =
  | { kind: 'new' }
  | { kind: 'edit' | 'assign' | 'cancel' | 'dispatch'; order: Order }
  | { kind: 'event'; schedule: Schedule; event: ScheduleEvent }
  | { kind: 'deliver'; dispatch: Dispatch }
  | null

const PRIORITY_TONE = { low: 'slate', normal: 'blue', high: 'amber', urgent: 'red' } as const

export function DispatchBoardPage() {
  const canWrite = useAuth().hasRole('operations')
  const toast = useToast()
  const board = useApi<Board>('/orders/board')
  const meta = useApi<Meta>('/meta')
  const [dialog, setDialog] = useState<Dialog>(null)
  const [query, setQuery] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const { refetch } = board

  useEffect(() => {
    const timer = setInterval(refetch, 30_000)
    return () => clearInterval(timer)
  }, [refetch])

  const done = (text: string) => {
    setDialog(null)
    setProblem(null)
    refetch()
    toast.success(text)
  }
  const attempt = async (action: () => Promise<unknown>) => {
    setProblem(null)
    try {
      await action()
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : 'Something went wrong.')
    }
  }
  // Loading and delivery use the same dialogs and endpoints as their own pages.
  const openEvent = (o: Order) =>
    attempt(async () => {
      const schedule = await api<Schedule>(`/schedules/${o.schedule_id}`)
      const event = nextEvent(schedule.status)
      if (!event) throw new ApiError(0, 'That load has changed. The board has been refreshed.')
      setDialog({ kind: 'event', schedule, event })
    }).finally(refetch)
  const openDelivery = (o: Order) =>
    attempt(async () => {
      const dispatch = await api<Dispatch>(`/dispatches/${o.dispatch_id}`)
      if (dispatch.status !== 'in_transit') throw new ApiError(0, 'That trip has changed. The board has been refreshed.')
      setDialog({ kind: 'deliver', dispatch })
    }).finally(refetch)

  if (!board.data) {
    return board.error ? <ErrorState message={board.error.message} onRetry={refetch} /> : <LoadingState label="Loading board…" />
  }
  const q = query.trim().toLowerCase()
  const orders = board.data.orders.filter((o) =>
    `${o.number} ${o.customer} ${o.truck?.label ?? ''} ${o.route.label}`.toLowerCase().includes(q),
  )

  const actions = (o: Order) => {
    if (!canWrite) return null
    if (o.stage === 'pending') {
      return (
        <>
          <button type="button" className={btnSmallPrimary} onClick={() => setDialog({ kind: 'assign', order: o })}>Assign truck</button>
          <button type="button" className={btnSmallGhost} onClick={() => setDialog({ kind: 'edit', order: o })}>Edit</button>
          <button type="button" className={btnSmallGhost} onClick={() => setDialog({ kind: 'cancel', order: o })}>Cancel</button>
        </>
      )
    }
    if (o.schedule_status === 'loaded') {
      return <button type="button" className={btnSmallPrimary} onClick={() => setDialog({ kind: 'dispatch', order: o })}>Dispatch</button>
    }
    if (o.stage === 'assigned' || o.stage === 'loading') {
      const event = nextEvent(o.schedule_status!)
      return (
        <>
          {event && <button type="button" className={btnSmallPrimary} onClick={() => openEvent(o)}>{EVENT_LABELS[event].action}</button>}
          {o.stage === 'assigned' && (
            <button type="button" className={btnSmallGhost}
              onClick={() => attempt(async () => { await api(`/orders/${o.id}/unassign`, { method: 'POST' }); done(`${o.number} returned to pending`) })}>
              Unassign
            </button>
          )}
        </>
      )
    }
    if (o.stage === 'dispatched' || o.stage === 'in_transit') {
      return (
        <>
          {o.stage === 'dispatched' && (
            <button type="button" className={btnSmallGhost}
              onClick={() => attempt(async () => { await api(`/dispatches/${o.dispatch_id}/confirm-transit`, { method: 'POST' }); done(`${o.load_ref} is in transit`) })}>
              Confirm in transit
            </button>
          )}
          <button type="button" className={btnSmallPrimary} onClick={() => openDelivery(o)}>Deliver</button>
        </>
      )
    }
    return null
  }

  return (
    <>
      <PageHeader title="Order Board" description="Each delivery order from request to delivery."
        actions={canWrite && (
          <button type="button" className={btnPrimary} onClick={() => setDialog({ kind: 'new' })}>
            <Plus className="size-4" aria-hidden /> New order
          </button>
        )} />
      {meta.data?.sample_data && <SampleDataBanner />}
      {problem && <p role="alert" className="mb-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{problem}</p>}
      <label className="relative mb-4 block max-w-md">
        <span className="sr-only">Search orders</span>
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted" aria-hidden />
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Order, customer, truck or route"
          className={`${inputClass} pl-9`} />
      </label>
      {board.data.unlinked_loads > 0 && (
        <p className="mb-3 text-sm text-ink">
          {board.data.unlinked_loads} open load(s) were booked without an order and are not shown here.{' '}
          <Link to="/loading-bays" className="font-semibold text-primary underline">Open Loading Bays</Link>
        </p>
      )}

      {/* Columns scroll sideways on narrow screens. */}
      <div className="flex gap-3 overflow-x-auto pb-3">
        {STAGES.map((stage) => {
          const cards = orders.filter((o) => o.stage === stage.value)
          return (
            <section key={stage.value} aria-label={stage.label} className="w-64 shrink-0 rounded-2xl bg-white/55 p-2.5 2xl:w-auto 2xl:flex-1">
              <h2 className="mb-2 flex items-center justify-between px-1 text-sm font-bold text-ink">
                {stage.label} <span className="rounded-full bg-white px-2 text-xs text-ink-muted">{cards.length}</span>
              </h2>
              {stage.value === 'delivered' && <p className="mb-2 px-1 text-xs text-ink-muted">Last {board.data!.delivered_window_hours} hours</p>}
              <ul className="space-y-2">
                {cards.map((o) => (
                  <li key={o.id} className={clsx('rounded-xl border bg-white p-3 text-sm shadow-sm', o.overdue ? 'border-red-300' : 'border-line')}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-bold whitespace-nowrap text-ink">{o.number}</span>
                      <StatusBadge status={o.priority} tone={PRIORITY_TONE[o.priority]} label={humanize(o.priority)} />
                    </div>
                    <p className="mt-1 font-semibold text-ink">{o.customer}</p>
                    <p className="text-ink-muted">{o.route.label} · {o.weight_tonnes} t</p>
                    {o.truck && <p className="text-ink">{o.truck.label} · {o.driver_name ?? 'No driver'}</p>}
                    {o.required_by && (
                      <p className={o.overdue ? 'font-semibold text-red-600' : 'text-ink-muted'}>
                        {o.overdue ? 'Late: due' : 'Due'} {formatDateTime(o.required_by)}
                      </p>
                    )}
                    {o.dispatch_id && (
                      <Link to={`/trips/${o.dispatch_id}`} className="mt-1 inline-block font-semibold text-primary hover:underline">
                        Trip {o.load_ref} →
                      </Link>
                    )}
                    <div className="mt-2 flex flex-wrap gap-1.5">{actions(o)}</div>
                  </li>
                ))}
                {cards.length === 0 && <li className="px-1 py-3 text-xs text-ink-muted">No orders</li>}
              </ul>
            </section>
          )
        })}
      </div>

      {(dialog?.kind === 'new' || dialog?.kind === 'edit') && (
        <OrderModal order={dialog.kind === 'edit' ? dialog.order : undefined} onClose={() => setDialog(null)}
          onSaved={(o) => done(`${o.number} saved`)} />
      )}
      {dialog?.kind === 'assign' && (
        <AssignModal order={dialog.order} onClose={() => setDialog(null)} onSaved={(o) => done(`${o.truck?.label} assigned to ${o.number}`)} />
      )}
      {dialog?.kind === 'cancel' && (
        <CancelOrderModal order={dialog.order} onClose={() => setDialog(null)} onSaved={(o) => done(`${o.number} cancelled`)} />
      )}
      {dialog?.kind === 'dispatch' && (
        <NewDispatchModal scheduleId={dialog.order.schedule_id!} routeId={dialog.order.route.id} onClose={() => setDialog(null)}
          onSaved={(d) => done(`${d.load_ref}: ${d.truck.label} dispatched`)} />
      )}
      {dialog?.kind === 'event' && (
        <EventModal schedule={dialog.schedule} event={dialog.event} onClose={() => setDialog(null)}
          onSaved={(s) => done(`${s.truck.label} updated`)} />
      )}
      {dialog?.kind === 'deliver' && (
        <DeliverModal dispatch={dialog.dispatch} graceMinutes={meta.data?.delay_grace_minutes ?? 15} onClose={() => setDialog(null)}
          onSaved={(d) => done(`${d.load_ref} delivered${d.is_delayed ? ' (late)' : ''}`)} />
      )}
    </>
  )
}
