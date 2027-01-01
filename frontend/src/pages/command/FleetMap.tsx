import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// Vite must bundle the tile worker together with the code it imports.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { Protocol } from 'pmtiles'
import { useEffect, useRef, useState } from 'react'
import { basemapKind, basemapStyle, outlineStyle } from './basemap'
import { clusterPoints } from './cluster'
import { placeCard } from './places'
import { PlaceSearch } from './PlaceSearch'
import { SOURCE_LABEL, statusInfo, type MapVehicle, type Position, type Site } from './types'

maplibregl.setWorkerUrl(workerUrl)
if (basemapKind === 'pmtiles') maplibregl.addProtocol('pmtiles', new Protocol().tile)

const KENYA: [[number, number], [number, number]] = [[33.6, -4.8], [41.2, 4.8]]

function vehicleElement(v: MapVehicle, selected: boolean, onSelect: () => void) {
  const status = statusInfo(v.map_status)
  const p = v.position!
  const el = document.createElement('button')
  el.type = 'button'
  el.className = `fleet-marker${selected ? ' is-selected' : ''}${p.source === 'simulated' ? ' is-simulated' : ''}${v.stale ? ' is-stale' : ''}`
  el.style.setProperty('--marker', status.color)
  el.setAttribute('aria-label', `${v.registration}, ${status.label}, ${SOURCE_LABEL[p.source]}`)
  el.addEventListener('click', onSelect)
  const dot = el.appendChild(document.createElement('span'))
  dot.className = 'fleet-marker-dot'
  // A direction arrow only when the fix reports a heading and the vehicle is moving.
  if (p.heading != null && (p.speed_kmh ?? 0) > 0) {
    dot.classList.add('has-heading')
    dot.style.transform = `rotate(${p.heading}deg)`
  }
  const label = el.appendChild(document.createElement('span'))
  label.className = 'fleet-marker-label'
  label.textContent = v.registration
  return el
}

function clusterElement(group: MapVehicle[], onOpen: () => void) {
  const el = document.createElement('button')
  el.type = 'button'
  el.className = `fleet-cluster${group.some((v) => v.position!.source === 'simulated') ? ' is-simulated' : ''}`
  el.textContent = String(group.length)
  el.title = group.map((v) => v.registration).join(', ')
  el.setAttribute('aria-label', `${group.length} vehicles close together: ${el.title}. Zoom in`)
  el.addEventListener('click', onOpen)
  return el
}

export function FleetMap({
  vehicles,
  sites,
  selectedId,
  trail,
  onSelect,
}: {
  vehicles: MapVehicle[]
  sites: Site[]
  selectedId: number | null
  trail: Position[]
  onSelect: (id: number) => void
}) {
  const container = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const [failed, setFailed] = useState(false)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    let instance: maplibregl.Map
    try {
      instance = new maplibregl.Map({
        container: container.current!,
        style: basemapStyle(),
        bounds: KENYA,
        attributionControl: { compact: true },
      })
    } catch {
      // No WebGL: the vehicle list still works.
      queueMicrotask(() => setFailed(true))
      return
    }
    instance.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    instance.addControl(new maplibregl.ScaleControl(), 'bottom-left')
    let styled = false
    instance.once('styledata', () => {
      styled = true
    })
    // The online style could not be fetched: fall back to the bundled outlines.
    instance.on('error', () => {
      if (styled || basemapKind !== 'streets') return
      styled = true
      setOffline(true)
      instance.setStyle(outlineStyle())
    })
    // Named places drawn by the street map can be clicked for their details.
    instance.on('click', (e) => {
      // Clicks on vehicle markers and popups are not clicks on the map.
      if (e.originalEvent.target !== instance.getCanvas()) return
      const hit = instance
        .queryRenderedFeatures(e.point)
        .find((f) => f.sourceLayer === 'poi' && f.properties.name)
      if (!hit) return
      const { name, subclass, class: kind } = hit.properties
      new maplibregl.Popup({ closeButton: true })
        .setLngLat(e.lngLat)
        .setDOMContent(placeCard({ name: String(name), kind: String(subclass ?? kind ?? ''), address: '', longitude: e.lngLat.lng, latitude: e.lngLat.lat }))
        .addTo(instance)
    })
    instance.once('load', () => {
      instance.addSource('trail', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      instance.addLayer({ id: 'trail', type: 'line', source: 'trail', paint: { 'line-color': '#0e6481', 'line-width': 3, 'line-dasharray': [2, 1] } })
      setMap(instance)
    })
    return () => {
      setMap(null)
      instance.remove()
    }
  }, [])

  useEffect(() => {
    if (!map) return
    const siteMarkers = sites.map((s) => {
      const el = document.createElement('span')
      el.className = 'fleet-site'
      el.textContent = s.name
      return new maplibregl.Marker({ element: el }).setLngLat([s.longitude, s.latitude]).addTo(map)
    })
    let markers: maplibregl.Marker[] = []
    const at = (v: MapVehicle): [number, number] => [v.position!.longitude, v.position!.latitude]
    const draw = () => {
      markers.forEach((m) => m.remove())
      const points = vehicles.filter((v) => v.position).map((v) => ({ item: v, ...map.project(at(v)) }))
      // At street level every vehicle is shown, however close.
      const radius = map.getZoom() >= 16 ? 0 : 28
      markers = clusterPoints(points, radius, (v) => v.id === selectedId).map((group) => {
        const first = group[0]
        const element =
          group.length === 1
            ? vehicleElement(first, first.id === selectedId, () => onSelect(first.id))
            : clusterElement(group, () => {
                const bounds = new maplibregl.LngLatBounds()
                group.forEach((v) => bounds.extend(at(v)))
                map.fitBounds(bounds, { padding: 80, maxZoom: 16 })
              })
        // Keep a group visible when the selected vehicle is parked on top of it.
        const selected = points.find((p) => p.item.id === selectedId)
        const covered = group.length > 1 && selected && group.some((v) => {
          const p = map.project(at(v))
          return Math.hypot(p.x - selected.x, p.y - selected.y) <= radius
        })
        return new maplibregl.Marker({ element, anchor: 'center', offset: covered ? [24, -18] : [0, 0] })
          .setLngLat(at(first))
          .addTo(map)
      })
    }
    draw()
    map.on('zoomend', draw)
    return () => {
      map.off('zoomend', draw)
      ;[...siteMarkers, ...markers].forEach((m) => m.remove())
    }
  }, [map, vehicles, sites, selectedId, onSelect])

  // Centre on the selection when it changes, not on every data refresh.
  const position = vehicles.find((v) => v.id === selectedId)?.position
  const latest = useRef(position)
  useEffect(() => {
    latest.current = position
  })
  useEffect(() => {
    const p = latest.current
    if (map && p) map.easeTo({ center: [p.longitude, p.latitude], zoom: Math.max(map.getZoom(), 7) })
  }, [map, selectedId])

  useEffect(() => {
    const source = map?.getSource('trail') as maplibregl.GeoJSONSource | undefined
    source?.setData({
      type: 'FeatureCollection',
      features: trail.length < 2 ? [] : [
        { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: trail.map((p) => [p.longitude, p.latitude]) } },
      ],
    })
  }, [map, trail])

  if (failed) {
    return (
      <div role="alert" className="grid h-full place-items-center p-6 text-center text-sm text-ink-muted">
        The map needs WebGL, which this browser does not provide. The vehicle list still shows every position source and time.
      </div>
    )
  }
  return (
    <div className="relative h-full w-full">
      <div ref={container} className="h-full w-full" role="region" aria-label="Fleet map" />
      {map && <PlaceSearch map={map} />}
      {offline && (
        <p role="status" className="absolute bottom-8 left-2 rounded-lg bg-white/95 px-3 py-1.5 text-xs text-ink shadow">
          Street map unavailable. Showing country outlines.
        </p>
      )}
    </div>
  )
}
