import type { LayerSpecification, StyleSpecification } from 'maplibre-gl'
import { feature } from 'topojson-client'
import type { Topology, GeometryCollection } from 'topojson-specification'
import world from 'world-atlas/countries-50m.json'

/**
 * Basemap choice, in order:
 *   VITE_MAP_PMTILES_URL  a self-hosted PMTiles extract (Protomaps schema): works offline
 *   VITE_MAP_TILE_URL     an online raster tile template, e.g. your tile provider
 *   VITE_MAP_STYLE_URL    a vector style; default OpenFreeMap (free, no key, streets and places)
 * Set VITE_MAP_STYLE_URL=none for the bundled country outlines with no network requests.
 * The outlines are also the fallback when the online style cannot be loaded.
 */
const PMTILES = import.meta.env.VITE_MAP_PMTILES_URL as string | undefined
const RASTER = import.meta.env.VITE_MAP_TILE_URL as string | undefined
const STYLE = (import.meta.env.VITE_MAP_STYLE_URL as string | undefined) || 'https://tiles.openfreemap.org/styles/liberty'
const ATTRIBUTION = (import.meta.env.VITE_MAP_ATTRIBUTION as string | undefined) ?? '© OpenStreetMap contributors'

export const basemapKind: 'pmtiles' | 'raster' | 'streets' | 'outline' =
  PMTILES ? 'pmtiles' : RASTER ? 'raster' : STYLE === 'none' ? 'outline' : 'streets'
export const pmtilesUrl = PMTILES

const SEA = '#cfe6ee'
const LAND = '#f4f7f5'

function vectorLayers(): LayerSpecification[] {
  return [
    { id: 'sea', type: 'background', paint: { 'background-color': SEA } },
    { id: 'earth', type: 'fill', source: 'base', 'source-layer': 'earth', paint: { 'fill-color': LAND } },
    { id: 'water', type: 'fill', source: 'base', 'source-layer': 'water', paint: { 'fill-color': SEA } },
    { id: 'roads', type: 'line', source: 'base', 'source-layer': 'roads', paint: { 'line-color': '#b7c4cc', 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.4, 14, 3] } },
    { id: 'borders', type: 'line', source: 'base', 'source-layer': 'boundaries', paint: { 'line-color': '#8fa5b2', 'line-width': 1 } },
  ]
}

export function basemapStyle(): StyleSpecification | string {
  if (PMTILES) {
    return {
      version: 8,
      sources: { base: { type: 'vector', url: `pmtiles://${PMTILES}`, attribution: ATTRIBUTION } },
      layers: vectorLayers(),
    }
  }
  if (RASTER) {
    return {
      version: 8,
      sources: { base: { type: 'raster', tiles: [RASTER], tileSize: 256, attribution: ATTRIBUTION } },
      layers: [{ id: 'base', type: 'raster', source: 'base' }],
    }
  }
  return basemapKind === 'streets' ? STYLE : outlineStyle()
}

export function outlineStyle(): StyleSpecification {
  const topology = world as unknown as Topology<{ countries: GeometryCollection }>
  return {
    version: 8,
    sources: {
      base: { type: 'geojson', data: feature(topology, topology.objects.countries), attribution: 'Natural Earth' },
    },
    layers: [
      { id: 'sea', type: 'background', paint: { 'background-color': SEA } },
      { id: 'land', type: 'fill', source: 'base', paint: { 'fill-color': LAND } },
      { id: 'borders', type: 'line', source: 'base', paint: { 'line-color': '#8fa5b2', 'line-width': 1 } },
    ],
  }
}
