"""Offline radial layout and circle packing for the declaration graph.

Adapted from model-family-tree/modeltree/galaxy.py, Copyright (c) 2026
Hesham Haroon, MIT. See THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass

import numpy as np

RELATIONS = ("finetune", "adapter", "quantized", "merge", "unknown", "root", "ghost")
GOLDEN = 0.6180339887498949


class _Node:
    __slots__ = ("i", "next", "previous")

    def __init__(self, i: int):
        self.i = i
        self.next = None
        self.previous = None


def pack_siblings(r: np.ndarray, pad: float = 0.0) -> tuple[np.ndarray, np.ndarray, float]:
    """Pack circles of radius r (in the given order) tightly; returns x, y and the enclosing radius."""
    n = len(r)
    rr = r.astype(np.float64) + pad
    x = np.zeros(n)
    y = np.zeros(n)
    if n == 0:
        return x, y, 0.0
    if n == 1:
        return x, y, float(rr[0] - pad)
    x[0], x[1] = -rr[1], rr[0]
    if n == 2:
        return x, y, float(rr[0] + rr[1] - pad)

    def place(b: int, a: int, c: int) -> None:
        dx, dy = x[b] - x[a], y[b] - y[a]
        d2 = dx * dx + dy * dy
        if d2:
            a2 = (rr[a] + rr[c]) ** 2
            b2 = (rr[b] + rr[c]) ** 2
            if a2 > b2:
                xx = (d2 + b2 - a2) / (2 * d2)
                yy = math.sqrt(max(0.0, b2 / d2 - xx * xx))
                x[c] = x[b] - xx * dx - yy * dy
                y[c] = y[b] - xx * dy + yy * dx
            else:
                xx = (d2 + a2 - b2) / (2 * d2)
                yy = math.sqrt(max(0.0, a2 / d2 - xx * xx))
                x[c] = x[a] + xx * dx - yy * dy
                y[c] = y[a] + xx * dy + yy * dx
        else:
            x[c] = x[a] + rr[c]
            y[c] = y[a]

    def intersects(a: int, b: int) -> bool:
        dr = rr[a] + rr[b] - 1e-6
        dx, dy = x[b] - x[a], y[b] - y[a]
        return dr > 0 and dr * dr > dx * dx + dy * dy

    def score(node: _Node) -> float:
        a, b = node.i, node.next.i
        ab = rr[a] + rr[b]
        dx = (x[a] * rr[b] + x[b] * rr[a]) / ab
        dy = (y[a] * rr[b] + y[b] * rr[a]) / ab
        return dx * dx + dy * dy

    place(1, 0, 2)
    a, b, c = _Node(0), _Node(1), _Node(2)
    a.next = c.previous = b
    b.next = a.previous = c
    c.next = b.previous = a
    i = 3
    while i < n:
        place(a.i, b.i, i)
        c = _Node(i)
        j, k = b.next, a.previous
        sj, sk = rr[b.i], rr[a.i]
        retry = False
        while True:
            if sj <= sk:
                if intersects(j.i, c.i):
                    b = j
                    a.next = b
                    b.previous = a
                    retry = True
                    break
                sj += rr[j.i]
                j = j.next
            else:
                if intersects(k.i, c.i):
                    a = k
                    a.next = b
                    b.previous = a
                    retry = True
                    break
                sk += rr[k.i]
                k = k.previous
            if j is k.next:
                break
        if retry:
            continue
        c.previous = a
        c.next = b
        a.next = b.previous = b = c
        aa = score(a)
        cc = c.next
        while cc is not b:
            ca = score(cc)
            if ca < aa:
                a, aa = cc, ca
            cc = cc.next
        b = a.next
        i += 1
    # enclosing circle: centre at the radius-weighted centroid, radius to the farthest edge; recentre
    cx, cy = float(np.average(x, weights=rr)), float(np.average(y, weights=rr))
    x -= cx
    y -= cy
    R = float(np.max(np.hypot(x, y) + rr)) - pad
    return x, y, R


@dataclass(frozen=True)
class Model:
    model_id: str
    family: str | None
    downloads: int | None
    ghost: bool


@dataclass
class GalaxyLayout:
    x: np.ndarray
    y: np.ndarray
    kind: np.ndarray
    size: np.ndarray
    order: list[int]
    clusters: list[str]
    families: list[dict]
    radius: float


def _radial_tree(root: int, children: list[list[tuple[int, int]]], seen: set[int], root_kind: int):
    """Place each reachable node once, using its first discovered tree edge for color."""
    nodes = [root]
    parents = [-1]
    depths = [0]
    kinds = [root_kind]
    seen.add(root)
    queue = deque([0])
    while queue:
        position = queue.popleft()
        for child, kind in children[nodes[position]]:
            if child in seen:
                continue
            seen.add(child)
            queue.append(len(nodes))
            nodes.append(child)
            parents.append(position)
            depths.append(depths[position] + 1)
            kinds.append(kind)

    count = len(nodes)
    x, y = np.zeros(count), np.zeros(count)
    if count == 1:
        return nodes, x, y, kinds, 1.0

    sizes = [1] * count
    for i in range(count - 1, 0, -1):
        sizes[parents[i]] += sizes[i]
    start, span, used = np.zeros(count), np.zeros(count), np.zeros(count)
    span[0] = 2 * math.pi
    rings = [0.0, 1.5]
    for layer_size in np.bincount(depths)[1:]:
        rings.append(math.sqrt(rings[-1] ** 2 + layer_size * 1.6 / math.pi) + 0.9)
    for i in range(1, count):
        parent = parents[i]
        span[i] = span[parent] * sizes[i] / (sizes[parent] - 1)
        start[i] = start[parent] + used[parent]
        used[parent] += span[i]
        depth = depths[i]
        fraction = (i * GOLDEN) % 1.0
        radius = math.sqrt(rings[depth] ** 2 + fraction * (rings[depth + 1] ** 2 - rings[depth] ** 2))
        angle = start[i] + span[i] / 2
        x[i], y[i] = radius * math.cos(angle), radius * math.sin(angle)
    return nodes, x, y, kinds, rings[-1] + 1.0


def layout(models: list[Model], children: list[list[tuple[int, int]]]) -> GalaxyLayout:
    has_parent = {child for edges in children for child, _ in edges}
    roots = sorted(
        (i for i, edges in enumerate(children) if edges and i not in has_parent),
        key=lambda i: (-len(children[i]), models[i].model_id),
    )
    groups = defaultdict(list)
    seen: set[int] = set()
    for root in roots:
        family = models[root].family or "Unclassified"
        groups[family].append(_radial_tree(root, children, seen, root_kind=5))
    for i, edges in enumerate(children):
        if i not in seen and (edges or i in has_parent):
            groups["Cycles and unrooted branches"].append(_radial_tree(i, children, seen, root_kind=4))

    packed = []
    for family, trees in groups.items():
        trees.sort(key=lambda tree: -tree[4])
        tx, ty, radius = pack_siblings(np.array([tree[4] for tree in trees]), pad=1.0)
        packed.append((family, trees, tx, ty, radius))
    packed.sort(key=lambda entry: (-entry[4], entry[0]))
    fx, fy, radius = pack_siblings(np.array([entry[4] for entry in packed]), pad=3.0)

    x = np.empty(len(seen), dtype="<f4")
    y = np.empty_like(x)
    kind = np.empty(len(seen), dtype=np.uint8)
    size = np.empty_like(kind)
    order, clusters, families = [], [], []
    for i, (family, trees, tx, ty, family_radius) in enumerate(packed):
        family_start = len(order)
        for j, (nodes, dx, dy, kinds, _) in enumerate(trees):
            part = slice(len(order), len(order) + len(nodes))
            x[part] = fx[i] + tx[j] + dx
            y[part] = fy[i] + ty[j] + dy
            kind[part] = [6 if models[node].ghost else code for node, code in zip(nodes, kinds)]
            downloads = [max(0, models[node].downloads or 0) for node in nodes]
            size[part] = np.minimum(255, np.log10(np.array(downloads, dtype=float) + 1) * 36)
            order.extend(nodes)
            clusters.extend([family] * len(nodes))
        families.append({
            "name": family,
            "x": round(float(fx[i]), 2),
            "y": round(float(fy[i]), 2),
            "radius": round(float(family_radius), 2),
            "points": len(order) - family_start,
        })
    return GalaxyLayout(x, y, kind, size, order, clusters, families, max(radius, 1.0))
