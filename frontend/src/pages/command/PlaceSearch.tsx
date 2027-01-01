import * as maplibregl from 'maplibre-gl'
import { Search, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { placeCard, searchEnabled, searchPlaces, type Place } from './places'

export function PlaceSearch({ map }: { map: maplibregl.Map }) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [found, setFound] = useState<{ query: string; places: Place[] | null }>({ query: '', places: [] })
  const marker = useRef<maplibregl.Marker | null>(null)
  const term = query.trim()

  useEffect(() => {
    if (!open || term.length < 3) return
    const abort = new AbortController()
    // Wait for a pause in typing: the public search service is shared.
    const timer = setTimeout(() => {
      searchPlaces(term, map.getCenter(), abort.signal)
        .then((places) => setFound({ query: term, places }))
        .catch(() => {
          if (!abort.signal.aborted) setFound({ query: term, places: null })
        })
    }, 400)
    return () => {
      clearTimeout(timer)
      abort.abort()
    }
  }, [map, term, open])

  useEffect(() => () => void marker.current?.remove(), [])

  if (!searchEnabled) return null

  const show = (place: Place) => {
    marker.current?.remove()
    const at: [number, number] = [place.longitude, place.latitude]
    marker.current = new maplibregl.Marker({ color: '#b91c1c' })
      .setLngLat(at)
      .setPopup(new maplibregl.Popup({ offset: 30 }).setDOMContent(placeCard(place)))
      .addTo(map)
    marker.current.togglePopup()
    map.flyTo({ center: at, zoom: 16 })
    setQuery(place.name)
    setOpen(false)
  }
  const clear = () => {
    marker.current?.remove()
    marker.current = null
    setQuery('')
    setOpen(false)
  }
  const current = found.query === term ? found.places : undefined

  return (
    <div className="absolute top-2 left-2 w-[min(20rem,calc(100%-4rem))]">
      <div className="flex items-center gap-2 rounded-xl border border-line bg-white px-3 shadow">
        <Search className="size-4 shrink-0 text-ink-muted" aria-hidden />
        <input
          type="search"
          value={query}
          maxLength={100}
          aria-label="Search places"
          placeholder="Search places"
          className="w-full bg-transparent py-2 text-sm text-ink outline-none [&::-webkit-search-cancel-button]:hidden"
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') setOpen(false)
            if (e.key === 'Enter' && current?.length) show(current[0])
          }}
        />
        {query && (
          <button type="button" aria-label="Clear search" onClick={clear}>
            <X className="size-4 text-ink-muted" aria-hidden />
          </button>
        )}
      </div>
      {open && term.length >= 3 && (
        <div className="mt-1 max-h-64 overflow-auto rounded-xl border border-line bg-white shadow">
          {current === undefined ? (
            <p role="status" className="px-3 py-2 text-sm text-ink-muted">Searching…</p>
          ) : current === null ? (
            <p role="alert" className="px-3 py-2 text-sm text-red-700">Place search is unavailable. Try again later.</p>
          ) : current.length === 0 ? (
            <p role="status" className="px-3 py-2 text-sm text-ink-muted">No places found.</p>
          ) : (
            <ul>
              {current.map((p, i) => (
                <li key={i}>
                  <button type="button" className="block w-full px-3 py-2 text-left hover:bg-surface-muted" onClick={() => show(p)}>
                    <span className="block text-sm font-semibold text-ink">{p.name}</span>
                    <span className="block text-xs text-ink-muted">{[p.kind, p.address].filter(Boolean).join(' · ')}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
