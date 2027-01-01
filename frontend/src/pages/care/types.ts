import type { Ref } from '../../lib/types'

export interface CareOverview {
  days: number
  services: {
    plan_id: number
    truck: Ref
    title: string
    interval_km: number | null
    interval_days: number | null
    state: 'overdue' | 'due_soon' | 'unknown' | 'ok'
    summary: string
    due_on: string | null
    due_km: number | null
  }[]
  faults: {
    id: number
    number: string
    truck: Ref
    severity: string
    category: string
    description: string
    started_at: string
    restored_at: string | null
    vehicle_down: boolean
    work_order: string | null
    work_order_status: string | null
  }[]
  records: {
    id: number
    truck: Ref
    performed_on: string
    odometer_km: number | null
    description: string
    vendor: string | null
    cost: number
  }[]
  vehicles: {
    truck: Ref
    faults: number
    downtime_minutes: number
    mtbf_hours: number | null
    mttr_minutes: number | null
    service_cost: number
    parts_cost: number
  }[]
}

export interface FuelOverview {
  days: number
  litres: number
  cost: number
  km_per_litre: number | null
  cost_per_km: number | null
  vehicles: {
    truck: Ref
    litres: number
    cost: number
    distance_km: number
    km_per_litre: number | null
    cost_per_km: number | null
    unusual: number
  }[]
  months: { month: string; litres: number; cost: number }[]
  records: {
    id: number
    truck: Ref
    driver_name: string | null
    filled_at: string
    litres: number
    total_cost: number
    odometer_km: number
    full_tank: boolean
    station: string | null
    km_per_litre: number | null
    unusual: boolean
  }[]
}

export const SERVICE_STATE = {
  overdue: { label: 'Overdue', tone: 'red' },
  due_soon: { label: 'Due soon', tone: 'amber' },
  unknown: { label: 'No odometer', tone: 'slate' },
  ok: { label: 'Scheduled', tone: 'green' },
} as const

export const money = (v: number) => `KES ${v.toLocaleString('en-KE', { maximumFractionDigits: 0 })}`
