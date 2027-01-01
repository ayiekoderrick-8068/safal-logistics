import type { Ref } from '../../lib/types'

export type Stage = 'pending' | 'assigned' | 'loading' | 'dispatched' | 'in_transit' | 'delivered' | 'cancelled'
export type Priority = 'low' | 'normal' | 'high' | 'urgent'

export interface Order {
  id: number
  number: string
  customer: string
  route: Ref
  weight_tonnes: number
  priority: Priority
  required_by: string | null
  notes: string | null
  stage: Stage
  overdue: boolean
  truck: Ref | null
  driver_name: string | null
  bay_name: string | null
  schedule_id: number | null
  schedule_status: 'scheduled' | 'arrived' | 'loading' | 'loaded' | 'departed' | null
  dispatch_id: number | null
  load_ref: string | null
}

export interface Board {
  orders: Order[]
  unlinked_loads: number
  delivered_window_hours: number
}

export interface Candidate {
  truck: Ref
  capacity_tonnes: number
  driver_name: string | null
  eligible: boolean
  reasons: string[]
  suggested: boolean
}

export interface Trip {
  id: number
  load_ref: string
  stage: Stage
  truck: Ref
  driver_name: string | null
  route: Ref
  order: Ref | null
  customer: string | null
  dispatched_at: string
  expected_arrival_at: string
  actual_arrival_at: string | null
  late_minutes: number
  is_late: boolean
  planned_distance_km: number
  travelled_distance_km: number | null
  received_by: string | null
  delivery_note: string | null
  notes: string | null
  timeline: { at: string; kind: string; label: string; detail: string | null }[]
}

export const STAGES: { value: Exclude<Stage, 'cancelled'>; label: string }[] = [
  { value: 'pending', label: 'Pending' },
  { value: 'assigned', label: 'Assigned' },
  { value: 'loading', label: 'Loading' },
  { value: 'dispatched', label: 'Dispatched' },
  { value: 'in_transit', label: 'In transit' },
  { value: 'delivered', label: 'Delivered' },
]
