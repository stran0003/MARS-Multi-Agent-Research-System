import type { EvoNode, Graph } from './model'

export const card = { width: 192, height: 82 }
const column = card.width + 104
const row = card.height + 34
type Point = { node: EvoNode; x: number; y: number; retry?: boolean }

export function relatives(id: string, links: Map<string, string[]>) {
  const found = new Set<string>()
  const stack = [id]
  while (stack.length) {
    const next = stack.pop()!
    if (found.has(next)) continue
    found.add(next)
    stack.push(...(links.get(next) ?? []))
  }
  return found
}

// Keep the real DAG for ancestry, comparison and merge depth. Only the drawn
// links follow iteration order, which can include independent baseline retries.
export function layout({ nodes, edges }: Graph) {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const parents = new Map(nodes.map(n => [n.id, new Set(n.parents)]))
  const children = new Map(nodes.map(n => [n.id, [] as string[]]))
  for (const { source, target } of edges) parents.get(target)?.add(source)
  const incoming = new Map(nodes.map(n => [n.id, [...parents.get(n.id)!].filter(id => byId.has(id))]))
  for (const [target, sources] of incoming) {
    for (const source of sources) children.get(source)!.push(target)
  }

  const roots = nodes.filter(n => n.kind !== 'candidate')
  const groups = new Map<string, EvoNode[]>()
  for (const node of nodes) {
    if (node.kind !== 'candidate') continue
    const route = node.route_id || node.id
    if (!groups.has(route)) groups.set(route, [])
    groups.get(route)!.push(node)
  }
  const points = new Map<string, Point>()
  const links: { source: string; target: string; progression?: boolean; retry?: boolean }[] = []
  const rows = Math.max(1, groups.size, roots.length)
  let height = (rows - 1) * row + card.height
  roots.forEach((node, i) => points.set(node.id, { node, x: 0, y: ((rows - roots.length) / 2 + i) * row }))
  const baseline = roots.find(n => n.kind === 'baseline')
  const routes = [...groups.keys()].sort((a, b) => a.localeCompare(b, 'en', { numeric: true }))
  routes.forEach((route, index) => {
    const members = groups.get(route)!.sort((a, b) => (a.iteration ?? 0) - (b.iteration ?? 0))
    const origin = members.find(n => n.origin)?.origin
    const hub: EvoNode = { id: 'proposal:' + route, kind: 'proposal', route_id: route, origin, title: origin?.title || route }
    const y = index * row
    points.set(hub.id, { node: hub, x: column, y })
    const firstParents = incoming.get(members[0].id)!
    const root = firstParents.find(id => byId.get(id)?.kind !== 'candidate') ?? baseline?.id
    if (root) links.push({ source: root, target: hub.id })
    members.forEach((node, i) => {
      const sources = incoming.get(node.id)!
      const previous = members[i - 1] ?? hub
      const stacked = sources.some(id => {
        const parent = byId.get(id)!
        return parent.kind === 'candidate' && parent.route_id === node.route_id
      })
      const retry = i > 0 && !stacked && sources.some(id => byId.get(id)?.kind === 'baseline')
      points.set(node.id, { node, x: (i + 2) * column, y, retry })
      links.push({ source: previous.id, target: node.id, progression: true, retry })
      for (const source of sources) {
        if (source === previous.id || (!i && source === root)) continue
        if (retry && source === root) continue
        links.push({ source, target: node.id })
      }
    })
  })

  // Shift merges past their real parents. A display chain can run counter to
  // dependency order, so depth is computed on the acyclic real edges alone.
  const pending = new Map(nodes.map(n => [n.id, incoming.get(n.id)!.length]))
  const queue = nodes.filter(n => !pending.get(n.id)).map(n => n.id)
  for (const source of queue) {
    for (const target of children.get(source)!) {
      const point = points.get(target)!
      point.x = Math.max(point.x, points.get(source)!.x + column)
      pending.set(target, pending.get(target)! - 1)
      if (!pending.get(target)) queue.push(target)
    }
  }
  for (const members of groups.values()) {
    let x = 2 * column
    for (const node of members) {
      const point = points.get(node.id)!
      point.x = Math.max(point.x, x)
      x = point.x + column
    }
  }
  const paths = links.map(({ source, target, progression, retry }) => {
    const start = points.get(source)!
    const end = points.get(target)!
    const x = start.x + card.width
    const y = start.y + card.height / 2
    const right = end.x - 5
    const next = end.y + card.height / 2
    const mid = (x + end.x) / 2
    let d = `M${x} ${y} C${mid} ${y},${mid} ${next},${right} ${next}`
    if (progression) {
      // The next iteration may be shifted right by a merge in another route.
      d = `M${x} ${y} H${right}`
    } else if (end.x - start.x !== column) {
      // Travel between rows, with vertical segments only in column gutters.
      const gap = (row - card.height) / 2
      const lane = end.y > 0 ? end.y - gap : end.y + card.height + gap
      height = Math.max(height, lane + 2)
      d = `M${x} ${y} H${x + 24} V${lane} H${right - 24} V${next} H${right}`
    }
    const repair = progression && end.node.repairs && end.node.repairs > 0
      ? { count: end.node.repairs, x: mid, y: y - 12 }
      : undefined
    return { source, target, d, retry, repair }
  })
  const width = Math.max(0, ...Array.from(points.values(), p => p.x)) + card.width
  return { width, height, parents: incoming, children, points, paths, groups }
}
