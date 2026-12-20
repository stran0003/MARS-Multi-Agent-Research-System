import type { Graph } from './model'

export const card = { width: 192, height: 82 }
const column = card.width + 104
const row = card.height + 34
type Slot = { order: number; y: number }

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

// Place each node after its last parent. Long edges reserve a lane in every
// intervening column so that a cross-route link never runs through a card.
export function layout({ nodes, edges }: Graph) {
  const parents = new Map(nodes.map(node => [node.id, [] as string[]]))
  const children = new Map(nodes.map(node => [node.id, [] as string[]]))
  const links = edges.filter(e => children.has(e.source) && parents.has(e.target))
  for (const { source, target } of links) {
    parents.get(target)!.push(source)
    children.get(source)!.push(target)
  }
  const rank = new Map(nodes.map(n => [n.id, 0]))
  const pending = new Map(nodes.map(n => [n.id, parents.get(n.id)!.length]))
  const queue = nodes.filter(n => !pending.get(n.id)).map(n => n.id)
  for (const source of queue) {
    for (const target of children.get(source)!) {
      rank.set(target, Math.max(rank.get(target)!, rank.get(source)! + 1))
      pending.set(target, pending.get(target)! - 1)
      if (!pending.get(target)) queue.push(target)
    }
  }
  const columns = Array.from({ length: Math.max(0, ...rank.values()) + 1 }, () => [] as Slot[])
  const points = new Map(nodes.map((node, order) => {
    const level = rank.get(node.id)!
    const point = { order, x: level * column, y: 0, node }
    columns[level].push(point)
    return [node.id, point]
  }))
  const routes = links.map(edge => {
    const start = points.get(edge.source)!
    const end = points.get(edge.target)!
    const slots: Slot[] = [start]
    for (let i = rank.get(edge.source)! + 1; i < rank.get(edge.target)!; i++) {
      const slot = { order: (start.order + end.order) / 2, y: 0 }
      columns[i].push(slot)
      slots.push(slot)
    }
    slots.push(end)
    return { ...edge, slots, start, end }
  })
  const height = (Math.max(1, ...columns.map(group => group.length)) - 1) * row + card.height
  for (const group of columns) {
    const offset = (height - card.height - (group.length - 1) * row) / 2
    group.sort((a, b) => a.order - b.order).forEach((slot, i) => { slot.y = offset + row * i })
  }
  const paths = routes.map(({ source, target, slots, start, end }) => {
    let x = start.x + card.width
    let y = start.y + card.height / 2
    let d = `M${x} ${y}`
    for (const slot of slots.slice(1)) {
      const next = slot.y + card.height / 2
      const mid = x + (column - card.width) / 2
      x += column - card.width
      d += ` C${mid} ${y},${mid} ${next},${slot === end ? x - 5 : x} ${next}`
      y = next
      if (slot !== end) {
        x += card.width
        d += ` H${x}`
      }
    }
    const repair = slots.length === 2 && start.y === end.y && end.node.repairs && end.node.repairs > 0
      ? { count: end.node.repairs, x: (start.x + card.width + end.x) / 2, y: y - 12 }
      : undefined
    return { source, target, d, repair }
  })
  return { width: (columns.length - 1) * column + card.width, height, parents, children, points, paths }
}
