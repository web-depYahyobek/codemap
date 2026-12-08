// Pure coordinate math for the minimap (model space <-> minimap pixels).
export interface Box {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface MinimapTransform {
  scale: number;
  ox: number;
  oy: number;
  bb: Box;
}

export function minimapTransform(bb: Box, width: number, height: number, pad = 6): MinimapTransform {
  const w = Math.max(1, bb.x2 - bb.x1);
  const h = Math.max(1, bb.y2 - bb.y1);
  const scale = Math.min((width - pad * 2) / w, (height - pad * 2) / h);
  const ox = (width - w * scale) / 2;
  const oy = (height - h * scale) / 2;
  return { scale, ox, oy, bb };
}

export function toMinimap(t: MinimapTransform, p: { x: number; y: number }) {
  return { x: t.ox + (p.x - t.bb.x1) * t.scale, y: t.oy + (p.y - t.bb.y1) * t.scale };
}

export function toModel(t: MinimapTransform, m: { x: number; y: number }) {
  return { x: t.bb.x1 + (m.x - t.ox) / t.scale, y: t.bb.y1 + (m.y - t.oy) / t.scale };
}

/** Pan value that centres the viewport on a model point. */
export function panToCenter(model: { x: number; y: number }, zoom: number, viewW: number, viewH: number) {
  return { x: viewW / 2 - model.x * zoom, y: viewH / 2 - model.y * zoom };
}

/** Cycles through a list: delta +1/-1, wraps around; current = -1 means "none yet". */
export function stepIndex(length: number, current: number, delta: number): number {
  if (length <= 0) return -1;
  if (current < 0) return delta >= 0 ? 0 : length - 1;
  return (((current + delta) % length) + length) % length;
}
