/** Place search through Photon (OpenStreetMap data). Set VITE_MAP_SEARCH_URL=none to turn it off. */
const SEARCH = (import.meta.env.VITE_MAP_SEARCH_URL as string | undefined) || 'https://photon.komoot.io/api'
export const searchEnabled = SEARCH !== 'none'

export interface Place {
  name: string
  kind: string
  address: string
  longitude: number
  latitude: number
}

interface PhotonFeature {
  geometry: { coordinates: [number, number] }
  properties: Record<string, string | undefined>
}

const words = (v: string) => v.replace(/_/g, ' ')

export function toPlaces(features: PhotonFeature[]): Place[] {
  return features.map(({ geometry, properties: p }) => {
    const street = [p.housenumber, p.street].filter(Boolean).join(' ')
    const address = [street, p.district, p.city, p.county, p.country].filter((v, i, all) => v && all.indexOf(v) === i).join(', ')
    const kind = p.osm_value && p.osm_value !== 'yes' ? p.osm_value : (p.osm_key ?? '')
    return {
      name: p.name || street || p.city || 'Unnamed place',
      kind: words(kind),
      address,
      longitude: geometry.coordinates[0],
      latitude: geometry.coordinates[1],
    }
  })
}

export async function searchPlaces(query: string, near: { lng: number; lat: number }, signal: AbortSignal) {
  const params = new URLSearchParams({ q: query, limit: '6', lat: near.lat.toFixed(3), lon: near.lng.toFixed(3) })
  const response = await fetch(`${SEARCH}?${params}`, { signal, credentials: 'omit' })
  if (!response.ok) throw new Error('Search failed')
  return toPlaces(((await response.json()) as { features: PhotonFeature[] }).features)
}

/** Popup content. Built with textContent because names come from public map data. */
export function placeCard(place: Place) {
  const card = document.createElement('div')
  const line = (text: string, className: string) => {
    if (!text) return
    const el = card.appendChild(document.createElement('p'))
    el.className = className
    el.textContent = text
  }
  line(place.name, 'text-sm font-bold text-ink')
  line(words(place.kind), 'text-xs capitalize text-ink-muted')
  line(place.address, 'text-xs text-ink')
  line(`${place.latitude.toFixed(5)}, ${place.longitude.toFixed(5)}`, 'text-xs text-ink-muted')
  return card
}
