import type { VehicleCategory, TruckStatus } from '../../lib/types'

export type MapStatus = TruckStatus | 'idle'
export type PositionSource = 'gps' | 'manual' | 'simulated'

export interface Position {
  latitude: number
  longitude: number
  recorded_at: string
  speed_kmh: number | null
  heading: number | null
  source: PositionSource
  note: string | null
}

export interface MapVehicle {
  id: number
  registration: string
  make: string | null
  model: string | null
  category: VehicleCategory | null
  capacity_tonnes: number
  status: TruckStatus
  map_status: MapStatus
  driver_name: string | null
  position: Position | null
  stale: boolean
  trip: {
    load_ref: string
    origin: string
    destination: string
    dispatched_at: string
    expected_arrival_at: string
    is_delayed: boolean
  } | null
}

export interface Site {
  id: number
  name: string
  latitude: number
  longitude: number
}

export interface CommandCentre {
  generated_at: string
  stale_after_minutes: number
  vehicles: MapVehicle[]
  sites: Site[]
  sites_without_coordinates: string[]
  counts: Partial<Record<MapStatus, number>>
  sample_data: boolean
}

export interface Device {
  id: number
  name: string
  truck_id: number
  registration: string
  is_active: boolean
  last_seen_at: string | null
}

export const MAP_STATUSES: { value: MapStatus; label: string; color: string }[] = [
  { value: 'available', label: 'Available', color: '#16a34a' },
  { value: 'loading', label: 'Loading', color: '#2563eb' },
  { value: 'in_transit', label: 'In transit', color: '#d97706' },
  { value: 'idle', label: 'Idle', color: '#7c3aed' },
  { value: 'maintenance', label: 'Maintenance', color: '#dc2626' },
  { value: 'out_of_service', label: 'Out of service', color: '#64748b' },
]

export const statusInfo = (s: MapStatus) => MAP_STATUSES.find((m) => m.value === s) ?? MAP_STATUSES[0]

export const SOURCE_LABEL: Record<PositionSource, string> = {
  gps: 'GPS device',
  manual: 'Entered manually',
  simulated: 'Simulated (not a real location)',
}
