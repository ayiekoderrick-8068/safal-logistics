import type { Driver, Ref } from '../../lib/types'

export interface Performance {
  trips: number
  on_time: number
  on_time_rate: number | null
  average_late_minutes: number | null
  distance_km: number
  incidents: number
}

export interface DriverIncident {
  id: number
  type: 'accident' | 'traffic_violation' | 'cargo_damage' | 'complaint' | 'other'
  severity: 'low' | 'medium' | 'high'
  occurred_at: string
  description: string
  trip: Ref | null
  resolved_at: string | null
  resolution: string | null
}

export interface DriverProfile {
  driver: Driver
  days: number
  performance: Performance
  trips: {
    id: number
    load_ref: string
    route: string
    truck: string
    dispatched_at: string
    actual_arrival_at: string | null
    status: string
    late_minutes: number
    is_late: boolean
  }[]
  incidents: DriverIncident[]
}

export const AVAILABILITY = {
  available: 'Available',
  off_duty: 'Off duty',
  on_leave: 'On leave',
} as const

/** What the driver is doing now: a trip overrides the roster setting. */
export function driverState(d: Driver): { label: string; tone: 'green' | 'blue' | 'amber' | 'slate' } {
  if (!d.is_active) return { label: 'Inactive', tone: 'slate' }
  if (d.on_trip) return { label: 'On a trip', tone: 'blue' }
  const availability = d.availability ?? 'available'
  return { label: AVAILABILITY[availability], tone: availability === 'available' ? 'green' : 'amber' }
}
