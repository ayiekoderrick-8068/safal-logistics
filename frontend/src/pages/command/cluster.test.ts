import { describe, expect, it } from 'vitest'
import { clusterPoints } from './cluster'

const points = [
  { item: 'a', x: 0, y: 0 },
  { item: 'b', x: 10, y: 0 },
  { item: 'c', x: 100, y: 0 },
]

describe('clusterPoints', () => {
  it('groups nearby markers and leaves distant ones', () => {
    expect(clusterPoints(points, 28, () => false)).toEqual([['a', 'b'], ['c']])
  })

  it('never hides the selected vehicle inside a group', () => {
    expect(clusterPoints(points, 28, (i) => i === 'a')).toEqual([['a'], ['b'], ['c']])
  })
})
