// WebGL point rendering adapted from model-family-tree/site/galaxy.js.
// Copyright (c) 2026 Hesham Haroon, MIT. See THIRD_PARTY_NOTICES.md.
import type { Theme } from '@/shared/theme'

import { mapPalette } from './palette'
import { clusterLabel, POINT_STYLES, type GalaxyCluster, type GalaxyMeta, type PointKind } from './api'

const VERTEX_SHADER = `#version 300 es
layout(location=0) in float x;
layout(location=1) in float y;
layout(location=2) in float kind;
layout(location=3) in float size;
uniform vec2 viewport, offset;
uniform float zoom, dpr;
uniform int filterKind;
uniform vec3 colors[7];
out vec3 color;
out float opacity;
void main() {
  vec2 p = vec2(x, y) * zoom + offset;
  gl_Position = filterKind < 0 || int(kind) == filterKind
    ? vec4(2.0 * p.x / viewport.x - 1.0, 1.0 - 2.0 * p.y / viewport.y, 0.0, 1.0)
    : vec4(2.0, 2.0, 0.0, 1.0);
  bool root = kind == 5.0;
  float base = root ? 3.2 : 0.9 + size / 255.0 * 1.7;
  gl_PointSize = clamp(base * sqrt(zoom), root ? 1.65 : 1.2, root ? 26.0 : 14.0) * dpr;
  color = colors[int(kind)];
  opacity = root ? clamp(zoom + 0.5, 0.65, 1.0) : clamp(0.58 + 0.15 * log(1.0 + zoom), 0.58, 0.95);
}`

const FRAGMENT_SHADER = `#version 300 es
precision mediump float;
in vec3 color;
in float opacity;
out vec4 pixel;
void main() {
  float d = distance(gl_PointCoord, vec2(0.5));
  float alpha = opacity * (1.0 - smoothstep(0.18, 0.5, d));
  pixel = vec4(color * alpha, alpha);
}`

function createProgram(gl: WebGL2RenderingContext) {
  const program = gl.createProgram()
  if (!program) throw new Error('Could not create the map shader.')
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX_SHADER], [gl.FRAGMENT_SHADER, FRAGMENT_SHADER]] as const) {
    const shader = gl.createShader(type)
    if (!shader) continue
    gl.shaderSource(shader, source)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
    gl.deleteShader(shader)
  }
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program)
    throw new Error('Could not initialize the map shader.')
  }
  return program
}

function rgb(hex: string): [number, number, number] {
  const value = Number.parseInt(hex.slice(1), 16)
  return [(value >> 16) / 255, ((value >> 8) & 255) / 255, (value & 255) / 255]
}

export function createRenderer(
  canvas: HTMLCanvasElement, overlay: HTMLCanvasElement, meta: GalaxyMeta, data: ArrayBuffer, initialTheme: Theme,
) {
  if (data.byteLength !== meta.n * 10) throw new Error('The layout coordinates do not match the model count.')
  const x = new Float32Array(data, 0, meta.n)
  const y = new Float32Array(data, 4 * meta.n, meta.n)
  const kinds = new Uint8Array(data, 8 * meta.n, meta.n)
  const sizes = new Uint8Array(data, 9 * meta.n, meta.n)
  const context = canvas.getContext('webgl2', { alpha: false, antialias: false })
  const labels = overlay.getContext('2d')
  if (!context || !labels) throw new Error('WebGL 2 is unavailable. Use model search to open a lineage graph.')
  const gl = context
  const ctx = labels
  const program = createProgram(gl)
  gl.useProgram(program)
  const buffers = [x, y, kinds, sizes].map((values, index) => {
    const buffer = gl.createBuffer()
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer)
    gl.bufferData(gl.ARRAY_BUFFER, values, gl.STATIC_DRAW)
    gl.enableVertexAttribArray(index)
    gl.vertexAttribPointer(index, 1, index < 2 ? gl.FLOAT : gl.UNSIGNED_BYTE, false, 0, 0)
    return buffer
  })
  gl.enable(gl.BLEND)
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
  const uniforms = {
    viewport: gl.getUniformLocation(program, 'viewport'),
    offset: gl.getUniformLocation(program, 'offset'),
    zoom: gl.getUniformLocation(program, 'zoom'),
    dpr: gl.getUniformLocation(program, 'dpr'),
    filterKind: gl.getUniformLocation(program, 'filterKind'),
    colors: gl.getUniformLocation(program, 'colors[0]'),
  }

  let palette = mapPalette[initialTheme]
  let width = 1, height = 1, dpr = 1, scale = 1
  let offsetX = 0, offsetY = 0
  let selected: number | null = null
  let cluster: GalaxyCluster | undefined
  let kind = -1
  let frame = 0

  const rangeStart = () => cluster?.start ?? 0
  const rangeEnd = () => cluster ? cluster.start + cluster.count : meta.n
  const matches = (index: number) => kind < 0 || kinds[index] === kind

  function draw() {
    frame = 0
    gl.clear(gl.COLOR_BUFFER_BIT)
    gl.uniform2f(uniforms.viewport, width, height)
    gl.uniform2f(uniforms.offset, offsetX, offsetY)
    gl.uniform1f(uniforms.zoom, scale)
    gl.uniform1f(uniforms.dpr, dpr)
    gl.uniform1i(uniforms.filterKind, kind)
    gl.drawArrays(gl.POINTS, rangeStart(), rangeEnd() - rangeStart())

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, width, height)
    ctx.textAlign = 'center'
    ctx.textBaseline = 'bottom'
    const labelsPlaced: { left: number; right: number; top: number; bottom: number }[] = []
    for (const family of meta.families) {
      if (cluster && family.name !== cluster.name) continue
      const r = family.radius * scale
      const cx = family.x * scale + offsetX, cy = family.y * scale + offsetY
      if (r < 25 || cx + r < 0 || cx - r > width || cy + r < 0 || cy - r > height) continue
      ctx.beginPath()
      ctx.arc(cx, cy, r, 0, Math.PI * 2)
      ctx.strokeStyle = palette.clusterOutline
      ctx.stroke()
      const fontSize = Math.min(18, Math.max(11, r / 8))
      ctx.font = `600 ${fontSize}px system-ui, sans-serif`
      const name = clusterLabel(family.name)
      const halfWidth = (ctx.measureText(name).width + 8) / 2
      const box = { left: cx - halfWidth, right: cx + halfWidth, top: cy - r - 8 - fontSize, bottom: cy - r - 2 }
      if (box.top < 0 || box.bottom > height || box.left < 0 || box.right > width ||
        labelsPlaced.some(label => box.left < label.right && box.right > label.left &&
        box.top < label.bottom && box.bottom > label.top)) continue
      labelsPlaced.push(box)
      ctx.fillStyle = palette.background
      ctx.beginPath()
      ctx.roundRect(box.left, box.top, halfWidth * 2, box.bottom - box.top, 4)
      ctx.fill()
      ctx.fillStyle = palette.clusterLabel
      ctx.fillText(name, cx, box.bottom - 2)
    }
    if (selected !== null) {
      ctx.beginPath()
      ctx.arc(x[selected] * scale + offsetX, y[selected] * scale + offsetY, 12, 0, Math.PI * 2)
      ctx.strokeStyle = palette.selected
      ctx.lineWidth = 1.5
      ctx.stroke()
      ctx.lineWidth = 1
    }
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(draw)
  }

  function setTheme(theme: Theme) {
    palette = mapPalette[theme]
    gl.clearColor(...rgb(palette.background), 1)
    gl.uniform3fv(uniforms.colors, POINT_STYLES.flatMap(({ color }) => rgb(color[theme])))
    schedule()
  }

  const fitScale = () => Math.min(width, height) / (2.18 * meta.radius)

  function fit() {
    scale = fitScale()
    offsetX = width / 2
    offsetY = height / 2
    schedule()
  }

  function fitCluster() {
    let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity
    for (let i = rangeStart(); i < rangeEnd(); i++) {
      left = Math.min(left, x[i]); right = Math.max(right, x[i])
      top = Math.min(top, y[i]); bottom = Math.max(bottom, y[i])
    }
    scale = Math.max(fitScale(), Math.min(width / Math.max(1, right - left + 4),
      height / Math.max(1, bottom - top + 4), Math.max(fitScale() * 2, 120)) * 0.75)
    offsetX = width / 2 - (left + right) * scale / 2
    offsetY = height / 2 - (top + bottom) * scale / 2
    schedule()
  }

  function resize() {
    const bounds = canvas.getBoundingClientRect()
    if (!bounds.width || !bounds.height) return
    offsetX += (bounds.width - width) / 2
    offsetY += (bounds.height - height) / 2
    width = bounds.width
    height = bounds.height
    dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = overlay.width = Math.round(width * dpr)
    canvas.height = overlay.height = Math.round(height * dpr)
    gl.viewport(0, 0, canvas.width, canvas.height)
    schedule()
  }

  const observer = new ResizeObserver(resize)
  observer.observe(canvas)
  setTheme(initialTheme)
  resize()
  fit()

  return {
    fit,
    setTheme,
    filter(group: GalaxyCluster | undefined, pointKind: PointKind | '') {
      const changedGroup = cluster?.name !== group?.name
      cluster = group
      kind = POINT_STYLES.findIndex(style => style.kind === pointKind)
      let count = 0
      for (let i = rangeStart(); i < rangeEnd(); i++) {
        if (matches(i)) count++
      }
      if (changedGroup) {
        if (cluster) fitCluster()
        else fit()
      } else {
        schedule()
      }
      return count
    },
    pan(dx: number, dy: number) {
      offsetX += dx
      offsetY += dy
      schedule()
    },
    zoom(factor: number, centerX = width / 2, centerY = height / 2) {
      const next = Math.max(fitScale() / 2, Math.min(Math.max(fitScale() * 2, 120), scale * factor))
      offsetX = centerX + (offsetX - centerX) * next / scale
      offsetY = centerY + (offsetY - centerY) * next / scale
      scale = next
      schedule()
    },
    focus(index: number) {
      scale = Math.max(scale, 12)
      offsetX = width / 2 - x[index] * scale
      offsetY = height / 2 - y[index] * scale
      schedule()
    },
    select(index: number | null) {
      selected = index
      schedule()
    },
    pick(px: number, py: number) {
      let hit: number | null = null
      let distance = (11 / scale) ** 2
      const wx = (px - offsetX) / scale, wy = (py - offsetY) / scale
      for (let i = rangeStart(); i < rangeEnd(); i++) {
        if (!matches(i)) continue
        const d = (x[i] - wx) ** 2 + (y[i] - wy) ** 2
        if (d < distance) {
          hit = i
          distance = d
        }
      }
      return hit
    },
    destroy() {
      observer.disconnect()
      cancelAnimationFrame(frame)
      for (const buffer of buffers) gl.deleteBuffer(buffer)
      gl.deleteProgram(program)
    },
  }
}
