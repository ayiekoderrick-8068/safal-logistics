export interface Point<T> {
  item: T
  x: number
  y: number
}

/** Group items whose screen positions are within `radius` pixels of a group's first member.
 * `alone` items are never grouped (the selected vehicle stays visible). */
export function clusterPoints<T>(points: Point<T>[], radius: number, alone: (item: T) => boolean): T[][] {
  const groups: { x: number; y: number; items: T[]; closed: boolean }[] = []
  for (const { item, x, y } of points) {
    const solo = alone(item)
    const group = solo ? undefined : groups.find((g) => !g.closed && Math.hypot(g.x - x, g.y - y) <= radius)
    if (group) group.items.push(item)
    else groups.push({ x, y, items: [item], closed: solo })
  }
  return groups.map((g) => g.items)
}
