import { describe, expect, it } from 'vitest'
import { placeCard, toPlaces } from './places'

describe('places', () => {
  it('turns search results into a name, kind and address', () => {
    const [place] = toPlaces([
      { geometry: { coordinates: [36.8, -1.3] }, properties: { name: 'Depot', osm_value: 'fuel_station', city: 'Nairobi', county: 'Nairobi', country: 'Kenya' } },
    ])
    expect(place).toEqual({ name: 'Depot', kind: 'fuel station', address: 'Nairobi, Kenya', longitude: 36.8, latitude: -1.3 })
  })

  it('never treats place names as HTML', () => {
    const card = placeCard({ name: '<img src=x onerror=alert(1)>', kind: '', address: '', longitude: 0, latitude: 0 })
    expect(card.querySelector('img')).toBeNull()
    expect(card.textContent).toContain('<img')
  })
})
