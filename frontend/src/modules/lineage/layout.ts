/**
 * 局部图布局：根在中间，上游往左，下游往右。
 *
 * 按层排布。加载下游分页时按已加载的顺序排布各批节点。
 */

import type { GraphEdge, GraphElements, GraphNode } from './api'

export interface LaidOutNode extends GraphNode {
  x: number
  y: number
  level: number
}

export interface LaidOutEdge extends GraphEdge {
  path: string
  ports: [{ x: number; y: number }, { x: number; y: number }]
}

export interface Layout {
  nodes: LaidOutNode[]
  edges: LaidOutEdge[]
  bounds: { x: number; y: number; width: number; height: number }
  hidden: number
}

export const NODE_W = 250
export const NODE_H = 56
const LEVEL_GAP = 94
const COLUMN_GAP = 38
const ROW_GAP = 14
const PER_COLUMN = 8
const EDGE_CLEARANCE = 16

type Column = { x: number; top: number; bottom: number }

/** Walk toward ancestors and descendants independently to exclude sibling branches. */
export function traceLineage(edges: LaidOutEdge[], selected: string) {
  const nodes = new Set([selected])
  const relations = new Set<string>()
  for (const side of ['source', 'target'] as const) {
    const next = side === 'source' ? 'target' : 'source'
    const byEndpoint = new Map<string, LaidOutEdge[]>()
    for (const edge of edges) {
      const group = byEndpoint.get(edge[side]) ?? []
      group.push(edge)
      byEndpoint.set(edge[side], group)
    }

    const visited = new Set([selected])
    const queue = [selected]
    for (let index = 0; index < queue.length; index++) {
      for (const edge of byEndpoint.get(queue[index]) ?? []) {
        relations.add(edge.id)
        const id = edge[next]
        if (visited.has(id)) continue
        visited.add(id)
        nodes.add(id)
        queue.push(id)
      }
    }
  }
  return { nodes, edges: relations }
}

export function layoutGraph(graph: GraphElements, maxPerLevel = 8): Layout {
  const byId = new Map(graph.nodes.map((node) => [node.id, node]))
  const level = new Map<string, number>([[graph.root, 0]])
  const incident = new Map<string, GraphEdge[]>()
  for (const edge of graph.edges) {
    for (const id of [edge.source, edge.target]) {
      const edges = incident.get(id) ?? []
      edges.push(edge)
      incident.set(id, edges)
    }
  }

  // 双向 BFS：走 parent 边往左（-1），走 child 边往右（+1）
  const queue: string[] = [graph.root]
  for (let index = 0; index < queue.length; index++) {
    const current = queue[index]
    const base = level.get(current) ?? 0
    for (const edge of incident.get(current) ?? []) {
      let next: string | null = null
      let delta = 0
      if (edge.target === current && !level.has(edge.source)) {
        next = edge.source
        delta = -1
      } else if (edge.source === current && !level.has(edge.target)) {
        next = edge.target
        delta = 1
      }
      if (next) {
        level.set(next, base + delta)
        queue.push(next)
      }
    }
  }

  // 落单节点（理论上不会有）挂在 0 层
  for (const node of graph.nodes) {
    if (!level.has(node.id)) level.set(node.id, 0)
  }

  const downloads = new Map(graph.nodes.map((node) => [node.id, node.downloads ?? -1]))

  const groups = new Map<number, string[]>()
  for (const [id, lv] of level) {
    const list = groups.get(lv) ?? []
    list.push(id)
    groups.set(lv, list)
  }

  // 普通局部图优先展示每层下载量最高的模型，分页图保留各批顺序。
  let hidden = 0
  for (const [lv, ids] of groups) {
    const cap = maxPerLevel
    if (Number.isFinite(maxPerLevel)) {
      ids.sort((a, b) => Number(b === graph.root) - Number(a === graph.root)
        || (downloads.get(b) ?? -1) - (downloads.get(a) ?? -1) || a.localeCompare(b))
    }
    if (ids.length <= cap) continue
    hidden += ids.length - cap
    groups.set(lv, ids.slice(0, cap))
  }

  const placed: LaidOutNode[] = []
  function place(id: string, level: number, x: number, y: number) {
    const node = byId.get(id)
    if (node) placed.push({ ...node, level, x, y })
  }

  for (const [index, id] of (groups.get(0) ?? []).entries()) {
    const row = Math.ceil(index / 2) * (index % 2 ? 1 : -1)
    place(id, 0, 0, row * (NODE_H + ROW_GAP))
  }
  for (const side of [-1, 1]) {
    const levels = [...groups.keys()].filter((lv) => Math.sign(lv) === side).sort((a, b) => side * (a - b))
    let distance = NODE_W + LEVEL_GAP
    for (const lv of levels) {
      const ids = groups.get(lv) ?? []
      for (let start = 0; start < ids.length; start += PER_COLUMN) {
        const column = ids.slice(start, start + PER_COLUMN)
        column.forEach((id, index) => {
          place(id, lv, side * distance, (index - (column.length - 1) / 2) * (NODE_H + ROW_GAP))
        })
        distance += NODE_W + COLUMN_GAP
      }
      distance += LEVEL_GAP - COLUMN_GAP
    }
  }

  const position = new Map(placed.map((node) => [node.id, node]))
  const columns = new Map<number, Column>()
  for (const node of placed) {
    const column = columns.get(node.x)
    if (column) {
      column.top = Math.min(column.top, node.y - NODE_H / 2)
      column.bottom = Math.max(column.bottom, node.y + NODE_H / 2)
    } else {
      columns.set(node.x, { x: node.x, top: node.y - NODE_H / 2, bottom: node.y + NODE_H / 2 })
    }
  }
  const edges: LaidOutEdge[] = []
  let minLaneY = 0
  let maxLaneY = 0
  for (const edge of graph.edges) {
    const from = position.get(edge.source)
    const to = position.get(edge.target)
    if (!from || !to) continue
    const { path, ports, laneY } = edgePath(from, to, columns.values())
    if (laneY !== undefined) {
      minLaneY = Math.min(minLaneY, laneY)
      maxLaneY = Math.max(maxLaneY, laneY)
    }
    edges.push({ ...edge, path, ports })
  }

  const xs = placed.map((n) => n.x)
  const ys = placed.map((n) => n.y)
  const minX = Math.min(0, ...xs) - NODE_W / 2
  const maxX = Math.max(0, ...xs) + NODE_W / 2
  const minY = Math.min(minLaneY, Math.min(0, ...ys) - NODE_H / 2)
  const maxY = Math.max(maxLaneY, Math.max(0, ...ys) + NODE_H / 2)

  return {
    nodes: placed,
    edges,
    bounds: { x: minX, y: minY, width: maxX - minX, height: maxY - minY },
    hidden,
  }
}

function edgePath(
  from: LaidOutNode,
  to: LaidOutNode,
  columns: Iterable<Column>,
): Pick<LaidOutEdge, 'path' | 'ports'> & { laneY?: number } {
  if (from.id === to.id) {
    const right = from.x + NODE_W / 2
    return {
      path: `M ${right} ${from.y + 10} C ${right + 30} ${from.y + 10}, ${right + 30} ${from.y - 10}, ${right + 3} ${from.y - 10}`,
      ports: [{ x: right, y: from.y + 10 }, { x: right + 3, y: from.y - 10 }],
    }
  }
  if (from.x === to.x) {
    const sign = Math.sign(to.y - from.y)
    const y1 = from.y + sign * NODE_H / 2
    const y2 = to.y - sign * (NODE_H / 2 + 3)
    if (Math.abs(to.y - from.y) > NODE_H + ROW_GAP) {
      const x = from.x + NODE_W / 2
      return {
        path: `M ${x} ${from.y} C ${x + 18} ${from.y}, ${x + 18} ${to.y}, ${x + 3} ${to.y}`,
        ports: [{ x, y: from.y }, { x: x + 3, y: to.y }],
      }
    }
    return { path: `M ${from.x} ${y1} L ${to.x} ${y2}`, ports: [{ x: from.x, y: y1 }, { x: to.x, y: y2 }] }
  }
  const sign = Math.sign(to.x - from.x)
  const x1 = from.x + sign * (NODE_W / 2 + 3)
  const x2 = to.x - sign * (NODE_W / 2 + 4)
  const ports: LaidOutEdge['ports'] = [{ x: x1, y: from.y }, { x: x2, y: to.y }]
  const between = [...columns].filter(({ x }) => x > Math.min(from.x, to.x) && x < Math.max(from.x, to.x))
  if (between.length) {
    // Route around intervening cards so a crossing cannot look like a dependency on that card.
    const top = Math.min(...between.map((column) => column.top)) - EDGE_CLEARANCE
    const bottom = Math.max(...between.map((column) => column.bottom)) + EDGE_CLEARANCE
    const laneY = from.y + to.y <= top + bottom ? top : bottom
    const depart = x1 + sign * 16
    const arrive = x2 - sign * 14
    const out = Math.sign(laneY - from.y)
    const inside = Math.sign(to.y - laneY)
    const outRadius = Math.min(8, Math.abs(laneY - from.y) / 2)
    const inRadius = Math.min(8, Math.abs(to.y - laneY) / 2)
    return {
      path: `M ${x1} ${from.y} H ${depart - sign * outRadius} Q ${depart} ${from.y} ${depart} ${from.y + out * outRadius}
        V ${laneY - out * outRadius} Q ${depart} ${laneY} ${depart + sign * outRadius} ${laneY}
        H ${arrive - sign * inRadius} Q ${arrive} ${laneY} ${arrive} ${laneY + inside * inRadius}
        V ${to.y - inside * inRadius} Q ${arrive} ${to.y} ${arrive + sign * inRadius} ${to.y} H ${x2}`,
      ports, laneY,
    }
  }
  const mid = (x1 + x2) / 2
  return { path: `M ${x1} ${from.y} C ${mid} ${from.y}, ${mid} ${to.y}, ${x2} ${to.y}`, ports }
}
